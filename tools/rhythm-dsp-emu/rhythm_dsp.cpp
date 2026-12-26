// SPDX-License-Identifier: GPL-3.0-only
// Runs the Circuit Rhythm's own sound program on the dsp56300 interpreter (GPL v3), one core at a time.
// docs/RHYTHM_DSP_LINK.md, roadmap step 5. Inputs come from `dsp_trace.py extract` on the owner's computer:
//   --boot FILE    the bootstrap stream the main chip sent to this core (count, address, words; several blocks)
//   --frames FILE  optional: the word-mode frames after boot, one per line "<us> <c|d> <hex word>"
//   --boot-times FILE  the trace time of each boot word (default: the boot file with -times.txt for .u24). With it,
//                  every time is the trace's own: the core starts after its load and frames arrive when they did.
//   --rom-boot     boot as the 56300 bootstrap ROM leaves things for an SPI slave boot: only the first block (the
//                  loader) goes into P memory, the SHI is enabled as a 24-bit SPI slave, and every later word of the
//                  stream is clocked in through the SHI at its recorded time, so the loader places its own payload.
//   --jit          run on dsp56300's JIT (exec()) instead of its interpreter; faster, but see runUntil.
//   --strobe MODE  what the main chip's PD0 strobe does on the DSP before each command frame: none (default), or
//                  irqa, irqb, irqd, raising that external interrupt (IRQA 0x10, IRQB 0x12, IRQD 0x16). dsp56300's
//                  SHI has no slave-select input, so ss is not offered. pc8 drives ESAI port C pin 8 (a GPIO input
//                  in core 0's setup) high for each command frame and low for data frames; pc8low the other way.
//   --core1 FILE   also run core 1 from its own bootstrap stream (ROM-style boot, with FILE's -times.txt), in step
//                  with core 0, sharing the shared RAM (030000-037FFF) and the inter-core block (ICC, Y:FFFFD0-DB)
//   --wav FILE     write what core 0 sends on its ESAI transmitters as a 24-bit WAV at 48,046.875 Hz, one channel per
//                  enabled transmitter and slot, and FILE.times.txt: the trace time of every 4800th frame. With --core1,
//                  core 1's ESAI goes to FILE with -core1 before .wav, if it sends any frames.
//   --peek A:ADDR:N  report core 0's words A:ADDR..ADDR+N-1 (A is x, y or p) when the first frame arrives and at the
//                  end, and how often they changed (sampled once a simulated millisecond). Repeatable.
//   --watch A:ADDR:N log every change of those words with its trace time (same sampling), and HCSR's control bits.
//   --snap [c0|c1]A:ADDR:N  write core 0's or core 1's words there to --snap-out FILE every --snap-ms (default 5)
//                  between --snap-from-us and --snap-to-us. Repeatable. DSP state: keep the file local.
//   --shi-level    keep the SHI receive interrupt asserted while HRNE (or HRFF) holds, as the hardware's level request
//                  does, instead of only when a word arrives (dsp56300's SHI raises it per word)
//   --no-trace     skip the per-instruction trace while frames arrive (interrupt, peripheral and shared-RAM counts)
//   --serve PORT   live link instead of --boot/--bytes: serve one RhythmDspLink client (tools/rhythm-renode) on
//                  127.0.0.1:PORT. Both cores boot from the live bytes (core 0 under PD9, core 1 under PD8) after each
//                  reset (PD6 low), run up to each message's time, and every SPI byte is answered with the byte the SHI
//                  shifts out. The strobe pulse (PD0 low) before a transfer drives port C pin 8 for that transfer.
// The program words are Novation's: keep inputs and the report's PC lists on that computer.
#include <algorithm>
#include <array>
#include <cstdint>
#include <deque>
#include <fstream>
#include <iostream>
#include <iterator>
#include <functional>
#include <map>
#include <unordered_map>
#include <memory>
#include <new>
#include <cstddef>
#include <cmath>
#include <cctype>
#include <regex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>
#include <arpa/inet.h>
#include <netinet/in.h>
#include <netinet/tcp.h>
#include <sys/socket.h>
#include <unistd.h>

#include "dsp56kEmu/disasm.h"
#include "dsp56kEmu/dsp.h"
#include "dsp56kEmu/memory.h"
#include "dsp56kEmu/opcodes.h"
#include "dsp56kEmu/peripherals.h"

using namespace dsp56k;

namespace
{
	struct Block { TWord count, address; std::vector<TWord> words; };
	struct Frame { double us; bool command; TWord word; };

	std::vector<TWord> readU24(const std::string& path)
	{
		std::ifstream f(path, std::ios::binary);
		if(!f) throw std::runtime_error("cannot open " + path);
		std::vector<unsigned char> b{std::istreambuf_iterator<char>(f), {}};
		if(b.empty() || b.size() % 3) throw std::runtime_error(path + ": not 24-bit big-endian words");
		std::vector<TWord> w;
		for(size_t i = 0; i < b.size(); i += 3) w.push_back((b[i] << 16) | (b[i + 1] << 8) | b[i + 2]);
		return w;
	}

	// DSP56300 bootstrap format: count, load address, count words; repeated.
	std::vector<Block> parseBoot(const std::vector<TWord>& w)
	{
		std::vector<Block> blocks;
		for(size_t i = 0; i < w.size();)
		{
			if(i + 2 > w.size()) throw std::runtime_error("boot stream ends inside a block header");
			Block b{w[i], w[i + 1], {}};
			if(i + 2 + b.count > w.size()) throw std::runtime_error("boot stream ends inside a block");
			b.words.assign(w.begin() + i + 2, w.begin() + i + 2 + b.count);
			blocks.push_back(std::move(b));
			i += 2 + blocks.back().count;
		}
		return blocks;
	}

	std::vector<Frame> readFrames(const std::string& path)
	{
		std::ifstream f(path);
		if(!f) throw std::runtime_error("cannot open " + path);
		std::vector<Frame> out;
		std::string line;
		while(std::getline(f, line))
		{
			if(line.empty() || line[0] == '#') continue;
			std::istringstream s(line);
			Frame fr{}; char kind = 0; std::string hex;
			if(!(s >> fr.us >> kind >> hex) || (kind != 'c' && kind != 'd')) throw std::runtime_error("bad frame line: " + line);
			fr.command = kind == 'c';
			fr.word = static_cast<TWord>(std::stoul(hex, nullptr, 16)) & 0xffffff;
			out.push_back(fr);
		}
		return out;
	}

	// --bytes: one transfer per line, "<us first byte> <us last byte> <c|d> <hex bytes>". The harness cuts each
	// transfer into words of the SHI's current size (HCSR HM1:HM0) as it delivers them. 8- and 16-bit words go in
	// left-aligned, as the SHI moves "the two most significant bytes" of its shift register into HRX (DSP56720RM 10.3.4).
	struct Transfer { double us0, us1; bool command; std::vector<uint8_t> bytes; };
	std::vector<Transfer> readTransfers(const std::string& path)
	{
		std::ifstream f(path);
		if(!f) throw std::runtime_error("cannot open " + path);
		std::vector<Transfer> out;
		std::string line;
		while(std::getline(f, line))
		{
			if(line.empty() || line[0] == '#') continue;
			std::istringstream s(line);
			Transfer t{}; char kind = 0; std::string hex;
			if(!(s >> t.us0 >> t.us1 >> kind >> hex) || (kind != 'c' && kind != 'd') || hex.size() % 2)
				throw std::runtime_error("bad transfer line: " + line.substr(0, 80));
			t.command = kind == 'c';
			for(size_t i = 0; i < hex.size(); i += 2) t.bytes.push_back(static_cast<uint8_t>(std::stoul(hex.substr(i, 2), nullptr, 16)));
			out.push_back(std::move(t));
		}
		return out;
	}

	std::vector<double> readTimes(const std::string& path)
	{
		std::ifstream f(path);
		std::vector<double> out;
		std::string line;
		while(std::getline(f, line))
			if(!line.empty() && line[0] != '#') out.push_back(std::stod(line));
		return out;
	}

	// Each instruction's memory operands, read once from its disassembly (kept in memory, never written out). Used by
	// the trace and to mirror the shared RAM between two cores. Everything reported from it is a count or an address.
	class OperandDecoder
	{
	public:
		static constexpr TWord Limit = 0x40000;
		struct Operand { char area; uint8_t mode; uint8_t r, n; int32_t disp; TWord abs; bool rd, wr; };
		static inline TWord ExtShared = 0x300000;   // --share-ext: external memory both cores see (--share-from)
		struct Decoded { std::vector<Operand> ops; bool writesHtx = false, rti = false, writesShared = false; };

		explicit OperandDecoder(Memory& _mem) : m_mem(_mem), m_disasm(m_opcodes), m_at(Limit, -1) {}

		// The P word changed (a load or a mirrored shared write): decode it again when it next runs
		void forget(TWord pc) { if(pc < Limit) m_at[pc] = -1; if(pc > 0 && pc - 1 < Limit) m_at[pc - 1] = -1; }

		const Decoded& get(TWord pc)
		{
			int32_t& at = m_at[pc];
			if(at >= 0) return m_decoded[at];
			static const std::regex absOp("^([pxyl]):(?:<<|<|>)?\\$([0-9a-f]+)");
			static const std::regex regOp("^([pxyl]):(-)?\\(r([0-7])(?:\\+n([0-7])|([+-])\\$([0-9a-f]+))?\\)");
			std::string text;
			m_disasm.disassemble(text, m_mem.get(MemArea_P, pc), m_mem.get(MemArea_P, pc + 1), 0, 0, pc);
			const std::string mn = text.substr(0, text.find(' '));
			const bool bitTest = mn == "jset" || mn == "jclr" || mn == "brset" || mn == "brclr" || mn == "btst" || mn == "jsset" ||
			                     mn == "jsclr" || mn == "bsset" || mn == "bsclr";
			const bool bitChange = mn == "bset" || mn == "bclr" || mn == "bchg";
			Decoded d;
			d.rti = mn == "rti";
			for(size_t pos = 0; pos + 1 < text.size(); ++pos)
			{
				if(text[pos + 1] != ':' || std::string("pxyl").find(text[pos]) == std::string::npos) continue;
				if(pos > 0 && text[pos - 1] != ' ' && text[pos - 1] != ',') continue;
				Operand op{text[pos], 0, 0, 0, 0, 0, true, false};
				op.wr = pos > 0 && text[pos - 1] == ',';   // "source,destination": after a comma it is written
				op.rd = !op.wr;
				if(bitTest) { op.rd = true; op.wr = false; }
				if(bitChange) op.rd = op.wr = true;
				std::smatch m;
				const std::string rest = text.substr(pos);
				if(std::regex_search(rest, m, absOp)) { op.abs = std::stoul(m[2].str(), nullptr, 16); }
				else if(std::regex_search(rest, m, regOp))
				{
					op.r = static_cast<uint8_t>(m[3].str()[0] - '0');
					if(m[2].matched) op.mode = 3;                                                     // -(rN)
					else if(m[4].matched) { op.mode = 2; op.n = static_cast<uint8_t>(m[4].str()[0] - '0'); }   // (rN+nN)
					else if(m[6].matched) { op.mode = 4; op.disp = static_cast<int32_t>(std::stol(m[6].str(), nullptr, 16)) * (m[5].str() == "-" ? -1 : 1); }
					else op.mode = 1;                                                                  // (rN), (rN)+, (rN)-, (rN)+nN
				}
				else { ++unparsed; continue; }
				if(op.area == 'x' && op.mode == 0 && op.abs == SHI::HTX && op.wr) d.writesHtx = true;
				if(op.wr && (op.mode != 0 || (op.abs >= 0x30000 && op.abs < 0x38000) || op.abs >= ExtShared)) d.writesShared = true;   // may write it
				d.ops.push_back(op);
			}
			at = static_cast<int32_t>(m_decoded.size());
			m_decoded.push_back(std::move(d));
			return m_decoded.back();
		}

		// The address an operand names with the address registers as they are now (before the instruction runs)
		static TWord address(const Operand& op, const DspRegs& r)
		{
			switch(op.mode)
			{
				case 1: return r.r[op.r].var & 0xffffff;
				case 2: return (r.r[op.r].var + r.n[op.n].var) & 0xffffff;
				case 3: return (r.r[op.r].var - 1) & 0xffffff;
				case 4: return (r.r[op.r].var + op.disp) & 0xffffff;
				default: return op.abs;
			}
		}

		uint64_t unparsed = 0;

	private:
		Memory& m_mem;
		Opcodes m_opcodes;
		Disassembler m_disasm;
		std::vector<int32_t> m_at;
		std::deque<Decoded> m_decoded;
	};

	// The DSP56724's inter-core communication block (ICC), Y:FFFFD0-FFFFDB in both cores, after the DSP56720/56721
	// reference manual (DSP56720RM rev 1.1, chapter 14; the 56724 is taken to have the same block). One core writes
	// ICDR1 (NMI) or ICDR3 (maskable interrupt) and the other reads it as ICDR2 or ICDR4, which clears the flag;
	// ICPR2 is a poll word the other core reads as ICPR1. Interrupts go to the other core at VBA+$2A (NMI) and +$2C.
	struct IccState
	{
		enum Reg : TWord { ICPR2 = 0xffffd0, ICPR1, ICAR4, ICCR4, ICDR4, ICAR3, ICCR3, ICDR3, ICCR2, ICDR2, ICCR1, ICDR1 };
		DSP* dsp[2] = {nullptr, nullptr};
		TWord icdr1[2] = {}, icdr3[2] = {}, icpr2[2] = {};
		bool nmi[2] = {}, mif[2] = {}, mie[2] = {}, ack[2] = {};
		uint64_t reads[2][12] = {}, writes[2][12] = {};
		TWord firstIcdr4Pc[2] = {}; uint64_t firstIcdr4Ic[2] = {};   // where and when each core first read ICDR4
		struct WriteStat { uint64_t count = 0, nonzero = 0; int lo = 0, hi = 0; };
		std::map<TWord, WriteStat> yWrites[2];   // every Y peripheral write by core
		std::vector<uint32_t> yTx[2];            // (low address byte << 24) | value, for ESAI_1/ESAI_3 transmit registers
		std::function<double()> now; double logFrom = 0, logTo = -1; std::vector<std::string> log;   // --snap-out: ICC writes in the snap window
		void note(int c, TWord addr, TWord v, TWord old)
		{
			if(logTo < 0 || !now || log.size() >= 200000) return;
			const double t = now();
			if(t < logFrom || t > logTo) return;
			std::ostringstream w; w << "ICC " << static_cast<uint64_t>(t) << " c" << c << std::hex << " " << addr << " " << old << " -> " << v;
			log.push_back(w.str());
		}

		TWord read(int c, TWord addr)
		{
			const int o = 1 - c;
			if(addr < ICPR2 || addr > ICDR1) return 0;
			++reads[c][addr - ICPR2];
			switch(addr)
			{
				case ICCR1: return (nmi[c] ? 0 : 4) | (nmi[c] ? 2 : 0);
				case ICDR2: { const TWord v = icdr1[o]; nmi[o] = false; return v; }
				case ICCR2: return (nmi[o] ? 0 : 4) | (nmi[o] ? 2 : 0);
				case ICCR3: return (mif[c] ? 2 : 0) | (mie[c] ? 1 : 0);
				case ICAR3: return ack[c] ? 1 : 0;
				case ICDR4: { const TWord v = icdr3[o]; if(!firstIcdr4Pc[c] && dsp[c]) { firstIcdr4Pc[c] = dsp[c]->getPC().toWord() | 0x1000000; firstIcdr4Ic[c] = dsp[c]->getInstructionCounter(); } if(mif[o]) { mif[o] = false; ack[o] = true; } return v; }
				case ICCR4: return (mif[o] ? 2 : 0) | (mie[o] ? 1 : 0);
				case ICAR4: return ack[o] ? 1 : 0;
				case ICPR1: return icpr2[o];
				case ICPR2: return icpr2[c];
				default: return 0;   // ICDR1 and ICDR3 are write only
			}
		}
		void write(int c, TWord addr, TWord v)
		{
			const int o = 1 - c;
			if(addr < ICPR2 || addr > ICDR1) return;
			++writes[c][addr - ICPR2];
			switch(addr)
			{
				case ICDR1: note(c, addr, v, icdr1[c]); icdr1[c] = v; nmi[c] = true; if(dsp[o]) dsp[o]->injectInterrupt(0x2A); break;
				case ICDR3: note(c, addr, v, icdr3[c]); icdr3[c] = v; mif[c] = true; if(mie[c] && dsp[o]) dsp[o]->injectInterrupt(0x2C); break;
				case ICCR3: mie[c] = v & 1; break;
				case ICAR3: if(v & 2) ack[c] = false; break;
				case ICPR2: if(v != icpr2[c]) note(c, addr, v, icpr2[c]); icpr2[c] = v; break;
				default: break;
			}
		}
	};

	// One core's Y peripherals: the ICC block, nothing else is modelled there
	class IccPeripherals final : public IPeripherals
	{
	public:
		IccPeripherals(IccState& _icc, int _core) : IPeripherals(PeripheralType::PeripheralsNop), m_icc(_icc), m_core(_core) {}
		uint32_t exec() noexcept { return MaxDelayCycles; }
	private:
		TWord read(TWord _addr, Instruction) override { return m_icc.read(m_core, _addr); }
		const TWord* readAsPtr(TWord, Instruction) override { return nullptr; }
		void write(TWord _addr, TWord _value) override
		{
			// every Y peripheral write (ESAI_1 / ESAI_3 and the rest are not modelled): count it, keep its range, and
			// keep the values written to ESAI_1/ESAI_3 TX0-TX5 (Y:FFFF80-85 / Y:FFFFA0-A5) for a local WAV
			auto& st = m_icc.yWrites[m_core][_addr];
			const int v = (_value & 0x800000) ? static_cast<int>(_value) - 0x1000000 : static_cast<int>(_value);
			if(!st.count) st.lo = st.hi = v;
			++st.count; if(_value) ++st.nonzero; st.lo = std::min(st.lo, v); st.hi = std::max(st.hi, v);
			if(((_addr >= 0xffff80 && _addr <= 0xffff85) || (_addr >= 0xffffa0 && _addr <= 0xffffa5)) && m_icc.yTx[m_core].size() < 20000000)
				m_icc.yTx[m_core].push_back((_addr & 0xff) << 24 | (_value & 0xffffff));
			m_icc.write(m_core, _addr, _value);
		}
		void reset() override {}
		void setSymbols(Disassembler&) const override {}
		void terminate() override {}
		IccState& m_icc;
		int m_core;
	};

	// dsp56300 picks its peripheral loop by the exact types it is given and accepts only PeripheralsNop (a final class)
	// for Y, though it never runs Y's peripherals. So the DSP is built with a PeripheralsNop, which is then replaced in
	// the same storage by the ICC peripherals; the DSP only reaches Y through IPeripherals' virtual read and write.
	class YSlot
	{
	public:
		YSlot() { new(m_storage) PeripheralsNop(); }
		~YSlot() { std::launder(reinterpret_cast<IPeripherals*>(m_storage))->~IPeripherals(); }
		IPeripherals* nop() { return std::launder(reinterpret_cast<IPeripherals*>(m_storage)); }
		void install(IccState& _icc, int _core, DSP& _dsp)
		{
			nop()->~IPeripherals();
			auto* p = new(m_storage) IccPeripherals(_icc, _core);
			p->setDSP(&_dsp);
		}
	private:
		alignas(std::max_align_t) unsigned char m_storage[std::max(sizeof(PeripheralsNop), sizeof(IccPeripherals))];
	};

	std::string hex6(TWord v);
	// Private X/Y addresses that were read but never held a non-zero word when read, as contiguous ranges, busiest first
	template<typename M> std::string zeroReads(const M& _reads, size_t _nonZeroIndex)
	{
		std::map<uint32_t, uint64_t> zero;   // area:address -> reads
		uint64_t distinct = 0;
		for(const auto& r : _reads)
		{
			const char area = static_cast<char>(r.first >> 24);
			if(!r.second[0] || (area != 'x' && area != 'y')) continue;
			++distinct;
			if(!r.second[_nonZeroIndex]) zero[r.first] = r.second[0];
		}
		struct Run { uint32_t first, last; uint64_t reads; };
		std::vector<Run> runs;
		for(const auto& z : zero)
		{
			if(!runs.empty() && runs.back().last + 1 == z.first) { runs.back().last = z.first; runs.back().reads += z.second; }
			else runs.push_back({z.first, z.first, z.second});
		}
		std::sort(runs.begin(), runs.end(), [](const Run& a, const Run& b) { return a.reads > b.reads; });
		std::ostringstream ss;
		ss << "distinct_read " << distinct << " always_zero " << zero.size() << " ranges " << runs.size();
		for(size_t i = 0; i < runs.size() && i < 16; ++i)
			ss << " " << static_cast<char>(runs[i].first >> 24) << ":" << hex6(runs[i].first & 0xffffff) << "-" << hex6(runs[i].last & 0xffffff)
			   << "=" << runs[i].reads;
		return ss.str();
	}

	// A 24-bit PCM WAV whose channel count is fixed by its first frame; the header is completed on close
	class WavWriter
	{
	public:
		~WavWriter() { close(); }
		bool open(const std::string& _path) { m_path = _path; m_file.open(_path, std::ios::binary); return static_cast<bool>(m_file); }
		bool isOpen() const { return m_file.is_open(); }
		void frame(const std::vector<TWord>& _channels)
		{
			if(!m_file) return;
			if(!m_channels) { m_channels = static_cast<uint32_t>(_channels.size()); header(0); }
			for(uint32_t c = 0; c < m_channels; ++c)
			{
				const TWord v = c < _channels.size() ? _channels[c] : 0;
				const char b[3] = {static_cast<char>(v & 0xff), static_cast<char>((v >> 8) & 0xff), static_cast<char>((v >> 16) & 0xff)};
				m_file.write(b, 3);
			}
			++m_frames;
		}
		void close()
		{
			if(!m_file.is_open()) return;
			if(m_channels) { m_file.seekp(0); header(m_frames); }
			m_file.close();
		}
		uint32_t channels() const { return m_channels; }
		uint64_t frames() const { return m_frames; }
	private:
		void header(uint64_t _frames)
		{
			auto u32 = [&](uint32_t v) { const char b[4] = {char(v), char(v >> 8), char(v >> 16), char(v >> 24)}; m_file.write(b, 4); };
			auto u16 = [&](uint16_t v) { const char b[2] = {char(v), char(v >> 8)}; m_file.write(b, 2); };
			const uint32_t data = static_cast<uint32_t>(_frames * m_channels * 3);
			m_file.write("RIFF", 4); u32(36 + data); m_file.write("WAVEfmt ", 8); u32(16); u16(1); u16(static_cast<uint16_t>(m_channels));
			u32(48047); u32(48047 * m_channels * 3); u16(static_cast<uint16_t>(m_channels * 3)); u16(24);   // 48,046.875 Hz, rounded
			m_file.write("data", 4); u32(data);
		}
		std::string m_path;
		std::ofstream m_file;
		uint32_t m_channels = 0;
		uint64_t m_frames = 0;
	};

	std::string hex6(TWord v) { std::ostringstream s; s << std::hex; s.width(6); s.fill('0'); s << (v & 0xffffff); return s.str(); }
}

int main(int argc, char** argv)
{
	std::string bootPath, framesPath, outPath, timesPath, core1Path, wavPath, bytesPath;
	std::vector<std::string> peekSpecs, watchSpecs, dumpSpecs;
	struct PokeAt { double us; char area; TWord addr, value; bool done; }; std::vector<PokeAt> pokesAt;
	std::string stepLogPath;   // --step-log FILE: every core 0 instruction in the --probe window, PC and data addresses (keep local)
	double wordLogFrom = -1, wordLogTo = -1;   // --word-log FROM_US TO_US: every word into core 0's SHI, to stderr
	bool romBoot = false, useJit = false, trace = true, shiLevel = false, holdFull = false, shareExt = false, strobeWhole = false;
	std::string strobe = "none";
	TWord memWords = 0x400000;      // --mem-words: X/Y/P words per core. The sample upload addresses words past 0x400000
	std::vector<std::pair<TWord, TWord>> flowRanges;   // --flow FROM TO (hex): the control flow of core 0's program there
	double probeFrom = -1, probeTo = -1;
	double splitUs = -1;
	int servePort = -1;   // --serve PORT
	bool serveReset = false;   // --serve-reset: also run dsp56300's hardware reset on PD6 (default: hold and reload only)
	double dmaLogMs = 0;   // --dma-log MS: core 0's DMA channels 0 and 1 every MS of trace time   // --split-us T: core 1's writes and PCs before and after trace time T   // --probe FROM_US TO_US: per-instruction look at core 0 in that window
	double watchFromUs = 0;         // --watch-from-us: log --watch changes only from this trace time on
	double holdMaxUs = 2e6;         // --hold-max-us: how long the run may go on to drain a held feed
	double spiHz = 21e6;            // --bytes: SPI2 clock. The recorder stamps a DMA burst's bytes with one time; the wire does not
	double mips = 245.76;           // 163,840 cycles per 32-frame block at 48,046.875 Hz (Arrhythmia's budget)
	std::vector<std::string> snapSpecs;   // --snap [c0|c1]A:ADDR:N: those words every --snap-ms, to --snap-out (DSP state, keep local)
	std::string snapOutPath; double snapMs = 5, snapFromUs = 0, snapToUs = 1e18;
	long c1AtPc = -1;               // --c1-at PC: from --watch-from-us on, log core 1's r0 and the words around it each time it reaches PC
	std::string disasmCore1Path;     // --disasm-core1 FILE: core 1's internal P memory at the end of the run, disassembled (keep local)
	std::string disasmEndPath;       // --disasm-end FILE: core 0's internal P memory at the end of the run, disassembled (keep local)
	std::string disasmPath;          // --disasm FILE: P memory as loaded, disassembled, then exit (Novation's program: keep the file local)
	std::string readyMode = "pc9";    // --serve: the ready pin the main chip waits on before a transfer: pc9 (port C pin 9, which
	                                 // core 0 raises on a mode word and drops once it has switched the SHI) or mode (the older guess)
	int readyCapUs = 2000;          // --serve: the longest the ready-pin wait runs core 0 (successful waits take about 150 us)
	double runUs = 200000;          // without frames: how long to run after boot
	for(int i = 1; i < argc; ++i)
	{
		const std::string a = argv[i];
		auto next = [&]() -> std::string { if(++i >= argc) throw std::runtime_error(a + " needs a value"); return argv[i]; };
		if(a == "--boot") bootPath = next();
		else if(a == "--frames") framesPath = next();
		else if(a == "--bytes") bytesPath = next();
		else if(a == "--out") outPath = next();
		else if(a == "--mips") mips = std::stod(next());
		else if(a == "--spi-hz") spiHz = std::stod(next());
		else if(a == "--mem-words") memWords = static_cast<TWord>(std::stoul(next(), nullptr, 0));
		else if(a == "--run-us") runUs = std::stod(next());
		else if(a == "--ready-cap-us") readyCapUs = std::stoi(next());
		else if(a == "--boot-times") timesPath = next();
		else if(a == "--rom-boot") romBoot = true;
		else if(a == "--serve") servePort = std::stoi(next());
		else if(a == "--serve-reset") serveReset = true;
		else if(a == "--jit") useJit = true;
		else if(a == "--strobe") strobe = next();
		else if(a == "--no-trace") trace = false;
		else if(a == "--shi-level") shiLevel = true;
		else if(a == "--hold-full") holdFull = true;
		else if(a == "--share-ext") shareExt = true;
		else if(a == "--strobe-whole") strobeWhole = true;
		else if(a == "--split-us") splitUs = std::stod(next());
		else if(a == "--dma-log") dmaLogMs = std::stod(next());
		else if(a == "--share-from") OperandDecoder::ExtShared = static_cast<TWord>(std::stoul(next(), nullptr, 16));
		else if(a == "--flow") { const TWord f = std::stoul(next(), nullptr, 16); flowRanges.push_back({f, static_cast<TWord>(std::stoul(next(), nullptr, 16))}); }
		else if(a == "--probe") { probeFrom = std::stod(next()); probeTo = std::stod(next()); }
		else if(a == "--hold-max-us") holdMaxUs = std::stod(next());
		else if(a == "--word-log") { wordLogFrom = std::stod(next()); wordLogTo = std::stod(next()); }
		else if(a == "--core1") core1Path = next();
		else if(a == "--wav") wavPath = next();
		else if(a == "--peek") peekSpecs.push_back(next());
		else if(a == "--watch") watchSpecs.push_back(next());
		else if(a == "--watch-from-us") watchFromUs = std::stod(next());
		else if(a == "--step-log") stepLogPath = next();
		else if(a == "--poke-at")
		{
			// --poke-at US x:ADDR=VALUE: one write to core 0's memory once its time passes US (diagnosis only, off by default)
			const double us = std::stod(next()); const std::string spec = next();
			const auto eq = spec.find('=');
			pokesAt.push_back({us, static_cast<char>(std::tolower(spec.at(0))), static_cast<TWord>(std::stoul(spec.substr(2, eq - 2), nullptr, 16)),
			                   static_cast<TWord>(std::stoul(spec.substr(eq + 1), nullptr, 16)), false});
		}
		else if(a == "--dump") dumpSpecs.push_back(next());
		else if(a == "--disasm") disasmPath = next();
		else if(a == "--disasm-core1") disasmCore1Path = next();
		else if(a == "--disasm-end") disasmEndPath = next();
		else if(a == "--snap") snapSpecs.push_back(next());
		else if(a == "--snap-out") snapOutPath = next();
		else if(a == "--snap-ms") snapMs = std::stod(next());
		else if(a == "--snap-from-us") snapFromUs = std::stod(next());
		else if(a == "--snap-to-us") snapToUs = std::stod(next());
		else if(a == "--c1-at") c1AtPc = std::stol(next(), nullptr, 16);
		else if(a == "--ready") readyMode = next();
		else { std::cerr << "usage: rhythm_dsp --boot FILE [--boot-times FILE] [--rom-boot] [--jit] [--frames FILE | --bytes FILE] [--strobe none|irqa|irqb|irqd|pc8|pc8low] [--shi-level] [--hold-full] [--share-ext [--share-from HEX]] [--strobe-whole] [--split-us T] [--probe FROM_US TO_US] [--no-trace] [--core1 FILE] [--wav FILE] [--peek A:ADDR:N] [--watch A:ADDR:N] [--dump A:ADDR:N:FILE] [--mips N] [--spi-hz N] [--mem-words N] [--run-us N] [--out FILE]\n"; return 2; }
	}
	const std::map<std::string, int> strobeVectors{{"none", -1}, {"irqa", 0x10}, {"irqb", 0x12}, {"irqd", 0x16}, {"pc8", -2}, {"pc8low", -3}};
	if(strobe == "ss") { std::cerr << "--strobe ss: dsp56300's SHI has no slave-select input to drive, so it cannot be modelled\n"; return 2; }
	if(!strobeVectors.count(strobe)) { std::cerr << "--strobe takes none, irqa, irqb, irqd, pc8 or pc8low\n"; return 2; }
	const int strobeVector = strobeVectors.at(strobe);
	const bool serve = servePort > 0;
	if(serve) holdFull = true;   // the main chip waits on the DSP's ready (HREQ) while its receive FIFO is full
	if(bootPath.empty() && !serve) { std::cerr << "--boot is required (or --serve PORT)\n"; return 2; }
	if(serve && (!bytesPath.empty() || !framesPath.empty() || romBoot)) { std::cerr << "--serve takes its bytes from the link: no --bytes, --frames or --rom-boot\n"; return 2; }

	try
	{
		const auto stream = serve ? std::vector<TWord>{} : readU24(bootPath);
		const auto blocks = serve ? std::vector<Block>{} : parseBoot(stream);
		if(timesPath.empty() && bootPath.size() > 4 && bootPath.compare(bootPath.size() - 4, 4, ".u24") == 0)
			timesPath = bootPath.substr(0, bootPath.size() - 4) + "-times.txt";
		std::vector<double> times;
		if(!timesPath.empty() && std::ifstream(timesPath)) times = readTimes(timesPath);
		if(!times.empty() && times.size() != stream.size()) throw std::runtime_error(timesPath + ": one time per boot word expected");
		if(romBoot && times.empty()) throw std::runtime_error("--rom-boot needs the boot word times (--boot-times)");

		// P, X and Y share their words from the shared RAM up (0x030000), as on the DSP56724.
		DefaultMemoryValidator validator;
		Memory memory(validator, memWords, memWords, 0x030000);
		Peripherals56362 periphX;
		IccState icc;
		YSlot ySlot0;
		DSP dsp(memory, &periphX, ySlot0.nop());
		ySlot0.install(icc, 0, dsp);
		// dsp56300 paces the ESAI by instructions here, two "samples" per frame. Without this it falls back to its
		// estimate of 2133 per sample, 57,609 frames per trace second at the default --mips; the chip runs 48,046.875 Hz
		const uint32_t esaiPerSample = static_cast<uint32_t>(std::lround(mips * 1e6 / 48046.875 / 2));
		periphX.getEsaiClock().setCyclesPerSample(esaiPerSample);
		icc.dsp[0] = &dsp;
		// No host audio thread here: the ESAI's default ring buffers would block the core on its first RX read
		// (nobody feeds input) or once 'full' of TX output. Feed silence and count what the core sends instead.
		uint64_t esaiRx = 0, esaiTx = 0;
		periphX.getEsai().setReadRxCallback([&](uint64_t& i, Audio::RxFrame& v) { v = {}; ++i; ++esaiRx; });
		// --wav: one channel per enabled transmitter (TE0-5 in TCR, X:FFFFB5) and per slot of the frame (TDC+1 in TCCR)
		WavWriter wav0, wav1;
		std::ofstream wavTimes;
		uint64_t txNonZero = 0, txSourceNonZero = 0;
		std::function<double()> traceNow = [] { return 0.0; };   // set once the start time is known
		std::vector<TWord> wavFrame;
		auto txToChannels = [&](Peripherals56362& px, const Audio::TxFrame& f)
		{
			const TWord te = px.read(0xffffb5, Nop) & 0x3f;
			wavFrame.clear();
			for(uint32_t slot = 0; slot < f.size(); ++slot)
				for(int t = 0; t < 6; ++t)
					if(te & (1u << t)) wavFrame.push_back(f[slot][t] & 0xffffff);
			return te;
		};
		periphX.getEsai().setWriteTxCallback([&](uint64_t& i, const Audio::TxFrame& f)
		{
			++i; ++esaiTx;
			if(!wav0.isOpen()) return;
			txToChannels(periphX, f);
			for(const TWord v : wavFrame) if(v) { ++txNonZero; break; }
			for(TWord a = 0x20; a < 0x28; ++a) if(memory.get(MemArea_X, a)) { ++txSourceNonZero; break; }
			if(wav0.frames() % 4800 == 0) wavTimes << wav0.frames() << " " << traceNow() << "\n";
			wav0.frame(wavFrame);
		});
		if(!wavPath.empty())
		{
			if(!wav0.open(wavPath)) throw std::runtime_error("cannot write " + wavPath);
			wavTimes.open(wavPath + ".times.txt");
			wavTimes.setf(std::ios::fixed); wavTimes.precision(1);
			wavTimes << "# wav frame, trace us\n";
		}

		// --rom-boot: the ROM has stored the loader (the first block) and jumps to it after its last word.
		// Otherwise every block goes straight to its address and the core starts at the last one.
		const size_t loaded = romBoot ? 1 : blocks.size();
		for(size_t bi = 0; bi < loaded; ++bi)
			for(TWord k = 0; k < blocks[bi].count; ++k)
				dsp.memWriteP(blocks[bi].address + k, blocks[bi].words[k]);   // through the DSP, so the JIT drops code it compiled for the zeroed memory
		const TWord entry = serve ? 0 : romBoot ? blocks.front().address : blocks.back().address;
		dsp.setPC(entry);
		const size_t loaderEnd = serve ? 0 : 2 + blocks.front().count;     // stream index after the loader's last word
		// Trace time at which the core starts: after the last word it was sent (or the ROM had), else the first frame.
		double tStart = serve ? 0 : times.empty() ? -1 : (romBoot ? times[loaderEnd - 1] : times.back());

		std::ostream* out = &std::cout;
		std::ofstream file;
		if(!outPath.empty()) { file.open(outPath); out = &file; }
		auto& o = *out;
		o << "BOOT blocks " << blocks.size();
		for(const auto& b : blocks) o << " [" << b.count << " @" << hex6(b.address) << "]";
		o << " entry " << hex6(entry) << "\n";

		// Which peripheral registers the program names, from a disassembly of what was loaded (addresses only).
		{
			Opcodes opcodes;
			Disassembler disasm(opcodes);
			std::map<std::string, int> refs;
			const std::regex any("([xy]):[<>]*\\$(ff[ef][0-9a-f]{3})");
			for(size_t bi = 0; bi < loaded; ++bi)
				for(TWord k = 0, n = blocks[bi].count; k < n; ++k)
				{
					const TWord pc = blocks[bi].address + k;
					std::string text;
					disasm.disassemble(text, memory.get(MemArea_P, pc), memory.get(MemArea_P, pc + 1), 0, 0, pc);
					for(std::sregex_iterator m(text.begin(), text.end(), any), e; m != e; ++m)
						++refs[(*m)[1].str() + ":" + (*m)[2].str()];
				}
			o << "PERIPHERAL_REFS";
			for(const auto& r : refs) o << " " << r.first << "=" << r.second;
			o << "\n";
		}

		if(!disasmPath.empty())
		{
			std::ofstream d(disasmPath);
			Opcodes opcodes;
			Disassembler disasm(opcodes);
			for(size_t bi = 0; bi < loaded; ++bi)
				for(TWord k = 0, n = blocks[bi].count; k < n; )
				{
					const TWord pc = blocks[bi].address + k;
					std::string text;
					const auto len = disasm.disassemble(text, memory.get(MemArea_P, pc), memory.get(MemArea_P, pc + 1), 0, 0, pc);
					d << hex6(pc) << " " << text << "\n";
					k += len ? len : 1;
				}
			return 0;
		}
		o.flush();

		std::map<TWord, uint64_t> pcHist;
		uint64_t steps = 0;
		auto& shi = periphX.getSHI();
		uint64_t htxOut = 0;                     // words the core wrote to HTX that a transfer then carried out
		shi.setCallbackTx([&](TWord) { ++htxOut; });

		// Everything the main chip clocks into the SHI after boot, in time order: the rest of the boot stream
		// (--rom-boot) and the recorded frames. It is delivered from the peripherals' exec callback, which runs
		// inside the core's execution: the interpreter runs a whole DO loop in one step, so a loader copying words
		// in a DO loop would never see them if the harness only delivered between steps.
		// A byte feed (--bytes) has frame set, isByte set and the byte in word; start marks a transfer's first byte.
		struct Feed { double us; TWord word; bool command; bool frame; bool isByte = false; bool start = false; };
		std::vector<Feed> feed;
		if(romBoot)
			for(size_t k = loaderEnd; k < stream.size(); ++k) feed.push_back({times[k], stream[k], false, false});
		const size_t streamItems = feed.size();
		std::vector<Frame> frames;
		if(!framesPath.empty())
		{
			frames = readFrames(framesPath);
			for(const auto& f : frames) feed.push_back({f.us, f.word, f.command, true});
		}
		else if(!bytesPath.empty())
		{
			// The rest of the harness keys off frames (first and last time, counts): one entry per transfer.
			// Bytes go out no faster than the SPI clock allows (8 clocks each), and never before the previous byte: a DMA
			// burst the recorder stamped with a single time is spread over the time the wire takes.
			const double byteUs = 8e6 / spiHz;
			double prev = -1e300;
			for(const auto& t : readTransfers(bytesPath))
			{
				const size_t n = t.bytes.size();
				for(size_t k = 0; k < n; ++k)
				{
					const double stamped = t.us0 + (n > 1 ? (t.us1 - t.us0) * k / (n - 1) : 0.0);
					prev = std::max(stamped, prev + byteUs);
					feed.push_back({prev, t.bytes[k], t.command, true, true, k == 0});
				}
				frames.push_back({t.us0, t.command, 0});
			}
			frames.push_back({feed.back().us, false, 0});
		}
		if(tStart < 0) tStart = frames.empty() ? 0 : frames.front().us;   // no boot times: frames start at once
		traceNow = [&] { return tStart + static_cast<double>(dsp.getInstructionCounter()) / mips; };

		double holdInstr = 0; bool held = false; uint64_t holds = 0;   // --hold-full
		double lastFifoBusy = -1e18; const double levelSettle = 16; uint64_t levelHolds = 0;   // --serve: strobe-level holds
		bool inRom = false;   // --rom-boot: the program jumped into the boot ROM ($FFxxxx), which the harness stands in for
		size_t next = 0;
		uint64_t unread = 0, sent = 0, framesUnread = 0, strobeRaised = 0, strobeRefused = 0;
		std::map<std::string, std::map<std::string, int>> replies;   // read command -> reply word -> count
		int pendingRead = -1;
		uint64_t wordsBySize[4] = {0, 0, 0, 0}, partialBytes = 0, fifoFullDrops = 0;
		TWord acc = 0; int accN = 0; bool accCommand = false, accFirst = false;
		struct LastCmd { double us; TWord word; int hm; }; LastCmd lastCmds[8] = {}; size_t lastCmdAt = 0;   // --serve: command frames, for READY_TIMEOUT
		int modeWant = -1;   // --serve: the SHI word size (HCSR HM) the last mode word asked for: 1 = 16-bit, 2 = 24-bit
		std::function<void(const Feed&)> deliverWord;
		// The SHI's DMA requests (DSP56720RM table 5-12: 13 HTX empty, 14 FIFO not empty, 15 FIFO full) are levels;
		// dsp56300's SHI raises none, so the harness does after every word and every step. With --shi-level the
		// receive interrupt is a level too.
		uint64_t dmaShiRequests = 0, overruns = 0, levelInterrupts = 0;
		Dma& dma = periphX.getDMA();
		auto shiRequests = [&]()
		{
			const TWord h = shi.read(SHI::HCSR);
			if(!(h & 1)) return;
			if(((h >> SHI::HCSR_HRNE) & 1) && dma.trigger(DmaChannel::RequestSource::ShiFifoNotEmpty)) ++dmaShiRequests;
			if(((h >> SHI::HCSR_HRFF) & 1) && dma.trigger(DmaChannel::RequestSource::ShiFifoFull)) ++dmaShiRequests;
			if(((h >> SHI::HCSR_HTDE) & 1) && dma.trigger(DmaChannel::RequestSource::ShiHtxEmpty)) ++dmaShiRequests;
			if(shiLevel)
			{
				const TWord hrie = (h >> SHI::HCSR_HRIE0) & 3;
				const TWord vec = hrie == 2 ? Vba_SHI_Receive_FIFO_Full : Vba_SHI_Receive_FIFO_Not_Empty;
				const bool level = hrie == 2 ? ((h >> SHI::HCSR_HRFF) & 1) : ((h >> SHI::HCSR_HRNE) & 1);
				if(hrie && level && !dsp.hasPendingInterrupt(vec) && dsp.injectInterrupt(vec)) ++levelInterrupts;
			}
		};
		// A word that arrives while the FIFO is full is lost (HROE): count them
		// ... by 100 ms of trace time, word size and command/data, for the OVERRUNS line
		std::map<std::string, uint64_t> overrunBins;
		double feedUs = 0; bool feedCommand = false;
		auto noteFull = [&]()
		{
			if(!((shi.read(SHI::HCSR) >> SHI::HCSR_HRFF) & 1)) return;
			++overruns;
			const TWord hm = (shi.read(SHI::HCSR) >> SHI::HCSR_HM0) & 3;
			std::ostringstream k;
			k << static_cast<long>(feedUs / 100000) * 100 << "ms/" << (hm == 0 ? 8 : hm == 1 ? 16 : 24) << (feedCommand ? "c" : "d");
			++overrunBins[k.str()];
		};
		auto deliver = [&](const Feed& f)
		{
			if(f.isByte)
			{
				if(f.start) { partialBytes += accN; acc = 0; accN = 0; accCommand = f.command; accFirst = true; }
				acc = (acc << 8) | (f.word & 0xff);
				++accN;
				const TWord hm = (shi.read(SHI::HCSR) >> SHI::HCSR_HM0) & 3;
				const int size = hm == 0 ? 1 : hm == 1 ? 2 : 3;
				if(accN < size) return;
				// Words of 8 or 16 bits go in left-aligned: the SHI keeps the shift register's top bytes and clears the rest.
				++wordsBySize[size];
				deliverWord({f.us, (acc << (8 * (3 - size))) & 0xffffff, accCommand && accFirst, true});
				acc = 0; accN = 0; accFirst = false;
				return;
			}
			deliverWord(f);
		};
		deliverWord = [&](const Feed& f)
		{
			feedUs = f.us; feedCommand = f.command;
			if(!f.frame)
			{
				if((shi.read(SHI::HCSR) >> SHI::HCSR_HRNE) & 1) ++unread;   // the previous word is still waiting
				noteFull();
				shi.exchange(f.word);
				shiRequests();
				return;
			}
			if((shi.read(SHI::HCSR) >> SHI::HCSR_HRNE) & 1) ++framesUnread;   // the core has not read the previous one
			if((shi.read(SHI::HCSR) >> SHI::HCSR_HRFF) & 1) ++fifoFullDrops;   // the FIFO is full: this word is lost
			if(strobeVector <= -2)
			{
				// The strobe as a level on port C pin 8, held from a command frame until the next data frame
				// --strobe-whole: the level stays as the transfer's first word set it for every word of a byte transfer
				const bool cmd = strobeWhole ? accCommand : f.command;   // (with --bytes)
				const bool high = cmd == (strobeVector == -2);
				periphX.getPortC().hostWrite(high ? (1u << 8) : 0u);
				if(f.command) ++strobeRaised;
			}
			if(f.command && strobeVector >= 0)
			{
				// The strobe comes before the command's transfer (dsp_trace.py find_strobe): an edge on the IRQ pin
				if(dsp.injectInterrupt(static_cast<TWord>(strobeVector))) ++strobeRaised; else ++strobeRefused;
			}
			// HTDE still set: the core has not written HTX since the last word went out, so the SHI sends that word again
			const bool stale = (shi.read(SHI::HCSR) >> SHI::HCSR_HTDE) & 1;
			noteFull();
			const TWord back = shi.exchange(f.word);
			shiRequests();
			++sent;
			// a mode word is any word with bit 21 that core 0 sees as a command (pc8 high): with --strobe-whole that is every
			// word of a command transfer, so the 16-bit request inside a bulk transfer counts, not only the first word
			if((strobeWhole ? accCommand : f.command) && ((f.word >> 21) & 1)) modeWant = ((f.word >> 8) & 1) ? 1 : 2;
			if(f.command) { lastCmds[lastCmdAt % 8] = {f.us, f.word, static_cast<int>((shi.read(SHI::HCSR) >> SHI::HCSR_HM0) & 3)}; ++lastCmdAt; }
			if(wordLogFrom >= 0 && f.us >= wordLogFrom && f.us <= wordLogTo)
				std::cerr << "WORD " << std::fixed << std::setprecision(3) << f.us << " ic " << dsp.getInstructionCounter() << " pc " << hex6(dsp.getPC().toWord())
					<< (f.command ? " c " : " d ") << hex6(f.word) << " pc8 " << ((periphX.getPortC().dspRead() >> 8) & 1)
					<< " x10 " << hex6(memory.get(MemArea_X, 0x10)) << " hcsr " << hex6(shi.read(SHI::HCSR)) << "\n";
			if(pendingRead >= 0 && !f.command && f.word == 0x400000)
			{
				++replies[hex6(static_cast<TWord>(pendingRead))][stale ? "stale(" + hex6(back) + ")" : hex6(back)];
				pendingRead = -1;
			}
			else
				pendingRead = (f.command && (f.word & 0x800000)) ? static_cast<int>(f.word) : -1;
		};
		// The trace while frames arrive: before every step, and from the exec callback, which the peripherals call
		// before every instruction once it asks to run again after one, inside the interpreter's DO loops too (but not
		// in a long interrupt). The instruction executed in the same step as an interrupt is taken goes unseen. Each instruction's memory operands are
		// read once from its disassembly (kept in memory, never written out) and evaluated with the address registers
		// at that moment. Everything reported is a count or an address.
		using Decoded = OperandDecoder::Decoded;
		OperandDecoder decoder0(memory);
		Opcodes traceOpcodes;
		Disassembler traceDisasm(traceOpcodes);
		const uint64_t& unparsedOperands = decoder0.unparsed;
		const auto& regs = dsp.readRegs();
		const auto& rr = regs.r;
		const auto& nn = regs.n;
		auto decode = [&](TWord pc) -> const Decoded& { return decoder0.get(pc); };

		bool traceOn = false;
		std::vector<std::pair<TWord, TWord>> slotTargets;    // vector slot -> the address its jump goes to
		std::map<TWord, uint64_t> taken;                     // vector slot -> handler entries seen
		std::array<uint64_t, 4> atMask{};                    // instructions by the interrupt mask in SR (I1:I0)
		uint64_t traced = 0, htxRuns = 0, operandsSeen = 0;
		TWord prevPc = 0;
		int inSlot = -1;                                     // the handler the core is in, from its entry to its RTI
		std::vector<std::array<uint64_t, 4>> periph(2 * 0x1000);    // x/y FFF000-FFFFFF: main r, main w, handler r, handler w
		std::vector<std::array<uint64_t, 4>> shared(0x8000);       // 030000-037FFF, the same
		std::vector<uint8_t> sharedWritten(0x8000), sharedReadUnwritten(0x8000);   // bit 0 main, bit 1 handler
		std::map<uint32_t, std::array<uint64_t, 3>> otherAccess;   // area:address -> reads, writes, reads that found non-zero
		std::array<std::map<uint32_t, uint64_t>, 2> writePages;   // main, handler: (area << 24 | page) -> writes
		auto startTrace = [&]()
		{
			const TWord vba = regs.vba.var & 0xffff00;
			static const std::regex target("(?:\\$|func_)([0-9a-f]+)\\s*$");   // the disassembler names jump targets func_<address>
			for(TWord slot = 0; slot < 0x100; slot += 2)
			{
				std::string text;
				traceDisasm.disassemble(text, memory.get(MemArea_P, vba + slot), memory.get(MemArea_P, vba + slot + 1), 0, 0, vba + slot);
				std::smatch m;
				if((text.rfind("jsr", 0) == 0 || text.rfind("jmp", 0) == 0) && std::regex_search(text, m, target))
					slotTargets.emplace_back(slot, std::stoul(m[1].str(), nullptr, 16));
			}
			traceOn = true;
		};
		uint64_t lastTraced = ~0ull;
		auto traceStep = [&]()
		{
			// Called before each step from runUntil, and from the exec callback, which sees the instructions inside a
			// DO loop but none inside a long interrupt (dsp56300 runs no peripherals there). Each instruction once.
			if(dsp.getInstructionCounter() == lastTraced) return;
			lastTraced = dsp.getInstructionCounter();
			const TWord pc = regs.pc.var;
			const unsigned mask = (regs.sr.var >> 8) & 3;
			++traced; ++atMask[mask];
			// A handler entry: the core is in the first words at a vector's jump target and was not just before
			// (the interrupt step itself runs the target's first instruction unseen).
			for(const auto& st : slotTargets)
				if(pc >= st.second && pc <= st.second + 2 && !(prevPc >= st.second && prevPc <= st.second + 2))
				{
					++taken[st.first];
					inSlot = static_cast<int>(st.first);
				}
			prevPc = pc;
			const int ctx = inSlot >= 0 ? 2 : 0;
			if(pc >= OperandDecoder::Limit) return;
			const Decoded& d = decode(pc);
			if(d.rti) inSlot = -1;   // this one still counts as the handler's
			if(d.writesHtx) ++htxRuns;
			operandsSeen += d.ops.size();
			for(const auto& op : d.ops)
			{
				TWord a = op.abs;
				const TWord r = rr[op.r].var;
				switch(op.mode)
				{
					case 1: a = r; break;
					case 2: a = r + nn[op.n].var; break;
					case 3: a = r - 1; break;
					case 4: a = r + op.disp; break;
					default: break;
				}
				a &= 0xffffff;
				if(op.wr && a < 0xfff000) ++writePages[ctx ? 1 : 0][(static_cast<uint32_t>(op.area) << 24) | (a >> 12)];
				if(a >= 0xfff000 && op.area != 'p')
				{
					for(int bank = 0; bank < 2; ++bank)
					{
						if((bank == 0 && op.area == 'y') || (bank == 1 && op.area == 'x')) continue;
						auto& c = periph[bank * 0x1000 + (a - 0xfff000)];
						if(op.rd) ++c[ctx]; if(op.wr) ++c[ctx + 1];
					}
				}
				else if(a >= 0x30000 && a < 0x38000)
				{
					const TWord i = a - 0x30000;
					if(op.rd) { ++shared[i][ctx]; if(!sharedWritten[i]) sharedReadUnwritten[i] |= ctx ? 2 : 1; }
					if(op.wr) { ++shared[i][ctx + 1]; sharedWritten[i] = 1; }
				}
				else
				{
					auto& c = otherAccess[(static_cast<uint32_t>(op.area) << 24) | a];
					if(op.rd) { ++c[0]; if(op.area != 'p' && a < 0x400000 && memory.get(op.area == 'x' ? MemArea_X : MemArea_Y, a)) ++c[2]; }
					if(op.wr) ++c[1];
				}
			}
		};

		// --core1: the second core in the same run, booted as the ROM leaves an SPI slave boot (its loader, then its
		// stream through its own SHI at the recorded times). It shares the shared RAM and the ICC block with core 0.
		// The cores run alternately: after each core 0 step, core 1 runs until it has caught up to the same trace time.
		// A shared-RAM word one core writes is copied into the other core's memory right after the instruction that
		// wrote it (the operand decoder says which; DMA writes to the shared RAM are not mirrored).
		struct Second
		{
			DefaultMemoryValidator validator;
			Memory memory;
			Peripherals56362 periphX;
			YSlot ySlot;
			DSP dsp{memory, &periphX, ySlot.nop()};
			OperandDecoder decoder{memory};
			Second(IccState& _icc, uint32_t _esaiPerSample, TWord _words) : memory(validator, _words, _words, 0x030000) { ySlot.install(_icc, 1, dsp); periphX.getEsaiClock().setCyclesPerSample(_esaiPerSample); }
		};
		std::unique_ptr<Second> c1;
		bool c0Run = !serve, c1Run = !serve, c1Hold = false;
		double serveTarget = 0;   // --serve: the instruction count runUntil is heading for (the exec callback comes back by then)   // --serve: a core runs once its loader has come in after a reset
		uint64_t esaiTx1 = 0, windowSyncs = 0, windowWords = 0;
		std::vector<TWord> sharedRef(0x8000, 0);   // the shared RAM as both cores last agreed on it
		std::vector<std::pair<double, TWord>> feed1;
		size_t next1 = 0;
		double tStart1 = 0;
		uint64_t steps1 = 0;
		std::map<TWord, uint64_t> pcHist1;
		if(!core1Path.empty() || serve)
		{
			const auto stream1 = serve ? std::vector<TWord>{} : readU24(core1Path);
			const auto blocks1 = serve ? std::vector<Block>{} : parseBoot(stream1);
			const auto times1 = serve ? std::vector<double>{} : readTimes(core1Path.substr(0, core1Path.size() - 4) + "-times.txt");
			if(times1.size() != stream1.size()) throw std::runtime_error(core1Path + ": needs one time per boot word in its -times.txt");
			c1 = std::make_unique<Second>(icc, esaiPerSample, memWords);
			icc.dsp[1] = &c1->dsp;
			c1->periphX.getEsai().setReadRxCallback([](uint64_t& i, Audio::RxFrame& v) { v = {}; ++i; });
			c1->periphX.getEsai().setWriteTxCallback([&](uint64_t& i, const Audio::TxFrame& f)
			{
				++i; ++esaiTx1;
				if(wavPath.empty()) return;
				if(!wav1.isOpen()) wav1.open(wavPath.substr(0, wavPath.size() - 4) + "-core1.wav");
				txToChannels(c1->periphX, f);
				wav1.frame(wavFrame);
			});
			if(!serve)
			{
				for(TWord k = 0; k < blocks1.front().count; ++k) c1->dsp.memWriteP(blocks1.front().address + k, blocks1.front().words[k]);
				c1->dsp.setPC(blocks1.front().address);
				c1->periphX.getSHI().write(SHI::HCSR, (1 << SHI::HCSR_HEN) | (1 << SHI::HCSR_HM1));
				const size_t end1 = 2 + blocks1.front().count;
				tStart1 = times1[end1 - 1];
				for(size_t k = end1; k < stream1.size(); ++k) feed1.emplace_back(times1[k], stream1[k]);
			}
		}
		struct Mirror { std::vector<TWord> pending; uint64_t last = ~0ull, words = 0; };
		Mirror mirror0, mirror1;
		// Note the shared words the instruction at PC will write (before it runs), once per instruction
		std::unordered_map<uint32_t, std::array<uint64_t, 2>> reads1;   // core 1: area:address -> reads, reads that found non-zero
		std::map<uint32_t, uint64_t> sharedReads1;
		std::array<std::map<uint32_t, uint64_t>, 2> sharedWrites1;   // core 1's writes to the shared window, before/after --split-us
		int c1Phase = 0;   // --split-us: 0 before, 1 after
		std::array<std::map<uint32_t, uint64_t>, 2> c1WritePages, c1Periph;   // core 1: area<<24|page and area<<24|address -> writes
		std::array<std::map<TWord, uint64_t>, 2> c1Pcs;
		std::map<uint32_t, uint64_t> c0Periph;            // core 0: area<<24|address -> writes (by instruction)
		std::map<uint64_t, uint64_t> c0SharedReadPcs;     // core 0: (area<<24 | 256-word block) << 16 | pc -> reads
		std::map<uint32_t, std::array<uint64_t, 3>> c0VoiceWords;   // core 0: voice-block word -> reads, non-zero reads, first pc   // core 1's reads in the shared window, by area:address
		auto noteShared = [&reads1, &sharedReads1, &sharedWrites1, &shareExt, &memWords, &c1Phase, &c1WritePages, &c1Periph, &c0Periph, &c0SharedReadPcs, &c0VoiceWords](DSP& self, OperandDecoder& dec, Mirror& m, bool trackReads = false)
		{
			if(self.getInstructionCounter() == m.last) return;
			m.last = self.getInstructionCounter();
			const TWord pc = self.getPC().toWord();
			if(pc >= OperandDecoder::Limit) return;
			const auto& d = dec.get(pc);
			if(trackReads)
				for(const auto& op : d.ops)
				{
					if(!op.rd || op.area == 'p') continue;
					const TWord a = OperandDecoder::address(op, self.readRegs());
					if(a >= 0x30000 && a < 0x38000) { ++sharedReads1[(static_cast<uint32_t>(op.area) << 24) | a]; continue; }
					if(a >= 0xfff000) continue;
					auto& c = reads1[(static_cast<uint32_t>(op.area) << 24) | a];
					++c[0];
					if(a < memWords && self.memory().get(op.area == 'x' ? MemArea_X : MemArea_Y, a)) ++c[1];
				}
			if(!trackReads)
				for(const auto& op : d.ops)
				{
					// core 0: its peripheral writes, and which of its instructions read the shared window
					if(op.area == 'p') continue;
					const TWord a = OperandDecoder::address(op, self.readRegs());
					const uint32_t ar = static_cast<uint32_t>(op.area) << 24;
					if(op.wr && a >= 0xfff000) ++c0Periph[ar | a];
					if(op.rd && a >= 0x30000 && a < 0x38000)
					{
						++c0SharedReadPcs[(ar | ((a >> 8) & 0xffff)) * 0x10000ull + pc];
						// per word of the voice blocks (0x030700-0x0308FF): reads, how many found it non-zero, first PC
						if(a >= 0x30700 && a < 0x30900)
						{
							auto& w = c0VoiceWords[ar | a];
							if(!w[0]) w[2] = pc;
							++w[0];
							if(self.memory().get(op.area == 'x' ? MemArea_X : MemArea_Y, a)) ++w[1];
						}
					}
				}
			if(trackReads)
				for(const auto& op : d.ops)
				{
					if(!op.wr || op.area == 'p') continue;
					const TWord a = OperandDecoder::address(op, self.readRegs());
					const uint32_t ar = static_cast<uint32_t>(op.area) << 24;
					if(a >= 0xfff000) ++c1Periph[c1Phase][ar | a]; else ++c1WritePages[c1Phase][ar | (a >> 12)];
					if(a >= 0x30000 && a < 0x38000) ++sharedWrites1[c1Phase][ar | a];
				}
			if(!d.writesShared) return;
			for(const auto& op : d.ops)
			{
				if(!op.wr) continue;
				const TWord a = OperandDecoder::address(op, self.readRegs());
				if((a >= 0x30000 && a < 0x38000) || (shareExt && a >= OperandDecoder::ExtShared && a < memWords)) m.pending.push_back(a);
			}
		};
		// ... and copy them to the other core once it has run
		bool mirroring = false;   // the harness itself is copying shared words: the write hooks ignore those
		auto flushShared = [&sharedRef, &mirroring](Memory& from, Mirror& m, DSP& to, OperandDecoder& toDec)
		{
			mirroring = true;
			for(const TWord a : m.pending)
			{
				const TWord v = from.get(MemArea_P, a);
				to.memWriteP(a, v);
				if(a < 0x38000) { sharedRef[a - 0x30000] = v; toDec.forget(a); }
				++m.words;
			}
			m.pending.clear();
			mirroring = false;
		};
		// Every write either core makes into the shared window (instructions, REP loops, modulo addressing and DMA
		// alike) goes to the other core after the step, instead of waiting for the next window sync
		if(c1)
		{
			auto hook = [&](Mirror& m) { return [&m, &mirroring, &shareExt, &memWords](EMemArea, TWord a)
			{
				if(mirroring) return;
				if((a >= 0x30000 && a < 0x38000) || (shareExt && a >= OperandDecoder::ExtShared && a < memWords)) m.pending.push_back(a);
			}; };
			dsp.writeHook = hook(mirror0);
			c1->dsp.writeHook = hook(mirror1);
		}
		if(c1)
		{
			c1->periphX.setExecCallback([&]() -> uint32_t
			{
				flushShared(c1->memory, mirror1, dsp, decoder0);
				noteShared(c1->dsp, c1->decoder, mirror1, true);
				const double now = static_cast<double>(c1->dsp.getInstructionCounter());
				while(next1 < feed1.size() && (feed1[next1].first - tStart1) * mips <= now)
					c1->periphX.getSHI().exchange(feed1[next1++].second);
				return 1;
			});
		}
		// Every simulated millisecond, compare the whole shared window in both cores with what they last agreed on, and
		// copy any word one of them changed that the instruction mirror did not see (DMA, or an operand it missed)
		uint64_t extWords = 0, extSyncs = 0;
		std::vector<TWord> extRef;
		auto syncExt = [&]()
		{
			// --share-ext: copy external words one core changed that the instruction mirror missed (interrupt steps)
			if(extRef.empty()) extRef.assign(memWords - OperandDecoder::ExtShared, 0);
			++extSyncs;
			for(TWord i = 0; i < memWords - OperandDecoder::ExtShared; ++i)
			{
				const TWord a = OperandDecoder::ExtShared + i, v0 = memory.get(MemArea_P, a), v1 = c1->memory.get(MemArea_P, a);
				if(v0 == v1) { extRef[i] = v0; continue; }
				if(v0 != extRef[i]) { c1->dsp.memWriteP(a, v0); extRef[i] = v0; }
				else { dsp.memWriteP(a, v1); extRef[i] = v1; }
				++extWords;
			}
		};
		auto syncWindow = [&]()
		{
			mirroring = true;
			if(shareExt && windowSyncs % 200 == 0) syncExt();
			++windowSyncs;
			for(TWord i = 0; i < 0x8000; ++i)
			{
				const TWord a = 0x30000 + i, v0 = memory.get(MemArea_P, a), v1 = c1->memory.get(MemArea_P, a);
				if(v0 == v1) { sharedRef[i] = v0; continue; }
				const bool to1 = v0 != sharedRef[i];
				if(icc.logTo >= 0 && icc.log.size() < 200000)
				{
					const double t = traceNow();
					if(t >= icc.logFrom && t <= icc.logTo)
					{
						std::ostringstream w; w << "MISS " << static_cast<uint64_t>(t) << (to1 ? " c0" : " c1") << " " << hex6(a) << " " << hex6(sharedRef[i]) << " -> " << hex6(to1 ? v0 : v1);
						icc.log.push_back(w.str());
					}
				}
				if(to1) { c1->dsp.memWriteP(a, v0); c1->decoder.forget(a); sharedRef[i] = v0; }
				else { dsp.memWriteP(a, v1); decoder0.forget(a); sharedRef[i] = v1; }
				++windowWords;
			}
			mirroring = false;
		};
		uint64_t nextSync = 0;
		struct Peek { EMemArea area; char name; TWord addr, count; std::vector<TWord> last, atFirst; uint64_t changes = 0; bool watch = false; };
		std::vector<Peek> peeks;
		std::vector<std::string> watchLog;
		std::vector<std::string> c1AtLog; std::map<TWord, uint64_t> c1AtCount;
		uint64_t watchDropped = 0;
		TWord lastHcsr = 0xffffffff;
		int lastShiIpl = -100;
		double iplOffUs = -1; std::map<TWord, uint64_t> afterOffPcs;   // where core 0 runs for 200 ms after it masks the SHI
		std::vector<std::string> allSpecs(peekSpecs);
		for(const auto& w : watchSpecs) allSpecs.push_back("!" + w);
		for(auto spec : allSpecs)
		{
			const bool watch = spec[0] == '!';
			if(watch) spec = spec.substr(1);
			Peek pk{};
			pk.name = static_cast<char>(std::tolower(spec.at(0)));
			pk.area = pk.name == 'x' ? MemArea_X : pk.name == 'y' ? MemArea_Y : MemArea_P;
			const auto c1p = spec.find(':', 2);
			pk.addr = static_cast<TWord>(std::stoul(spec.substr(2, c1p - 2), nullptr, 16));
			pk.count = c1p == std::string::npos ? 1 : static_cast<TWord>(std::stoul(spec.substr(c1p + 1)));
			pk.watch = watch;
			peeks.push_back(pk);
		}
		auto peekRead = [&](const Peek& pk) { std::vector<TWord> v; for(TWord i = 0; i < pk.count; ++i) v.push_back(memory.get(pk.area, pk.addr + i)); return v; };
		auto peekSample = [&]()
		{
			const double nowUs = tStart + dsp.getInstructionCounter() / mips;
			for(auto& pk : peeks)
			{
				auto v = peekRead(pk);
				if(!pk.last.empty() && v != pk.last)
				{
					++pk.changes;
					if(pk.watch)
						for(TWord i = 0; i < pk.count; ++i)
							if(v[i] != pk.last[i])
							{
								if(nowUs < watchFromUs) continue;
								if(watchLog.size() >= 4000) { ++watchDropped; continue; }
								std::ostringstream w;
								w << "WATCH " << static_cast<uint64_t>(nowUs) << " " << pk.name << ":" << hex6(pk.addr + i) << " " << hex6(pk.last[i]) << " -> " << hex6(v[i]);
								watchLog.push_back(w.str());
							}
				}
				pk.last = std::move(v);
			}
			if(!watchSpecs.empty())
			{
				const TWord h = shi.read(SHI::HCSR) & 0x3fff;
				if(h != lastHcsr)
				{
					std::ostringstream w;
					w << "WATCH " << static_cast<uint64_t>(nowUs) << " hcsr_control " << hex6(h);
					if(watchLog.size() < 4000) watchLog.push_back(w.str()); else ++watchDropped;
					lastHcsr = h;
				}
				// the SHI receive interrupt's priority (IPRP): -1 means the core has masked it
				const int ipl = int(dsp.getInterruptLevel(0x44));
				if(iplOffUs >= 0 && nowUs < iplOffUs + 200000) ++afterOffPcs[dsp.getPC().toWord()];
				if(ipl != lastShiIpl)
				{
					std::ostringstream w;
					w << "WATCH " << static_cast<uint64_t>(nowUs) << " shi_rx_ipl " << ipl << " pc " << hex6(dsp.getPC().toWord());
					if(ipl < 0) iplOffUs = nowUs;
					if(watchLog.size() < 4000) watchLog.push_back(w.str()); else ++watchDropped;
					lastShiIpl = ipl;
				}
			}
		};
		uint64_t nextPeek = 0, nextDmaLog = 0, nextSnap = 0;
		struct Snap { int core; char name; EMemArea area; TWord addr, count; };
		std::vector<Snap> snaps;
		for(auto spec : snapSpecs)
		{
			Snap sn{0, 0, MemArea_X, 0, 1};
			if(spec.size() > 2 && spec[0] == 'c') { sn.core = spec[1] - '0'; spec = spec.substr(2); }
			sn.name = static_cast<char>(std::tolower(spec.at(0)));
			sn.area = sn.name == 'x' ? MemArea_X : sn.name == 'y' ? MemArea_Y : MemArea_P;
			const auto c = spec.find(':', 2);
			sn.addr = static_cast<TWord>(std::stoul(spec.substr(2, c - 2), nullptr, 16));
			sn.count = c == std::string::npos ? 1 : static_cast<TWord>(std::stoul(spec.substr(c + 1)));
			snaps.push_back(sn);
		}
		std::ofstream snapOut;
		if(!snaps.empty() && !snapOutPath.empty()) { snapOut.open(snapOutPath); icc.now = traceNow; icc.logFrom = snapFromUs; icc.logTo = snapToUs; }
		auto snapSample = [&]()
		{
			const double nowUs = tStart + dsp.getInstructionCounter() / mips;
			if(nowUs < snapFromUs || nowUs > snapToUs) return;
			for(const auto& sn : snaps)
			{
				if(sn.core == 1 && !c1) continue;
				auto& mem = sn.core == 1 ? c1->memory : memory;
				snapOut << "SNAP " << static_cast<uint64_t>(nowUs) << " c" << sn.core << sn.name << ":" << hex6(sn.addr);
				for(TWord i = 0; i < sn.count; ++i) snapOut << " " << hex6(mem.get(sn.area, sn.addr + i));
				snapOut << "\n";
			}
		};
		std::vector<std::string> dmaLog;
		auto advanceCore1 = [&]()
		{
			if(!c1Run) return;
			if(c1Hold)
			{
				// --serve: core 1's loader takes its next block (count, address, words) through the SHI inside one DO loop,
				// which the interpreter runs as one step: it waits there until the whole block has come over the link
				if(feed1.size() < 2 || feed1.size() < 2 + static_cast<size_t>(feed1[0].second)) return;
				c1Hold = false;
			}
			const double t = tStart + dsp.getInstructionCounter() / mips;   // core 0's trace time now
			const double target = (t - tStart1) * mips;
			while(static_cast<double>(c1->dsp.getInstructionCounter()) < target)
			{
				if(c1AtPc >= 0 && c1->dsp.getPC().toWord() == static_cast<TWord>(c1AtPc))
				{
					const double nowUs = tStart + static_cast<double>(dsp.getInstructionCounter()) / mips;
					const TWord r0 = c1->dsp.readRegs().r[0].var & 0xffffff;
					const TWord voice = c1->memory.get(MemArea_Y, 0x1405);
					if(nowUs >= watchFromUs && (c1AtCount[voice & 0xff]++ % 8) == 0)
					{
						std::ostringstream w;
						w << "C1AT " << static_cast<uint64_t>(nowUs) << " voice " << voice << " r0 " << hex6(r0);
						for(int k = -2; k <= 2; ++k)
							w << " x" << k << " " << hex6(c1->memory.get(MemArea_X, (r0 + k) & 0xffffff)) << " y" << k << " " << hex6(c1->memory.get(MemArea_Y, (r0 + k) & 0xffffff));
						if(c1AtLog.size() < 8000) c1AtLog.push_back(w.str());
					}
				}
				noteShared(c1->dsp, c1->decoder, mirror1, true);
				c1->dsp.execInterpreter();
				flushShared(c1->memory, mirror1, dsp, decoder0);
				if((++steps1 & 0x3f) == 0)
				{
					++pcHist1[c1->dsp.getPC().toWord()];
					if(splitUs >= 0) ++c1Pcs[c1Phase][c1->dsp.getPC().toWord()];
				}
				if(splitUs >= 0 && !c1Phase && tStart + static_cast<double>(dsp.getInstructionCounter()) / mips >= splitUs) c1Phase = 1;
			}
		};

		// --probe: in a window of trace time, every instruction of core 0: the path to the moment the SHI receive
		// interrupt is masked (addresses only), and which data addresses the core reads before and after it
		std::ofstream stepLog; if(!stepLogPath.empty()) stepLog.open(stepLogPath);
		std::deque<TWord> probeRing;
		std::vector<TWord> probePath;
		double probeMaskUs = -1;
		std::map<uint32_t, std::array<uint64_t, 2>> probeReads;   // area:address -> reads before, after the mask
		std::array<uint64_t, 2> probeInstr{};
		std::map<std::string, uint64_t> probeHigh;
		std::string probeMaskInfo, probeLastWrites;
		std::vector<std::string> probeNext; uint64_t probeMaskIc = 0;
		std::array<TWord, 16> probeRegsBefore{};
		TWord probeIprp = 0xffffffff; uint64_t probeLastIc = 0; std::vector<std::string> probeIprpLog;   // "phase pc area:address" -> writes to FFF000 and up
		std::map<TWord, uint64_t> probeAfterPcs;
		int probeIpl = -100;
		auto probeStep = [&]()
		{
			const double nowUs = tStart + static_cast<double>(dsp.getInstructionCounter()) / mips;
			if(nowUs < probeFrom || nowUs > probeTo) return;
			const TWord pc = regs.pc.var & 0xffffff;
			const int ipl = int(dsp.getInterruptLevel(0x44));
			const TWord iprp = periphX.read(0xfffffe, Nop);
			if(probeIprp != 0xffffffff && iprp != probeIprp && probeIprpLog.size() < 20)
				probeIprpLog.push_back(hex6(probeIprp) + "->" + hex6(iprp) + "@" + std::to_string(static_cast<uint64_t>(nowUs)) + " after_pc " +
				                       (probeRing.empty() ? std::string("?") : hex6(probeRing.back())) + " now_pc " + hex6(pc) +
				                       " ic_gap " + std::to_string(dsp.getInstructionCounter() - probeLastIc));
			if(probeIprp != 0xffffffff && iprp != probeIprp && probeIprpLog.size() < 20)
			{
				std::string w = "regs_before";
				for(int i = 0; i < 8; ++i) w += " r" + std::to_string(i) + "=" + hex6(probeRegsBefore[i]) + "/m" + hex6(probeRegsBefore[8 + i]);
				w += " regs_after";
				for(int i = 0; i < 8; ++i) w += " r" + std::to_string(i) + "=" + hex6(regs.r[i].var & 0xffffff) + "/m" + hex6(regs.m[i].var & 0xffffff);
				probeIprpLog.push_back(w);
			}
			for(int i = 0; i < 8; ++i) { probeRegsBefore[i] = regs.r[i].var & 0xffffff; probeRegsBefore[8 + i] = regs.m[i].var & 0xffffff; }
			probeIprp = iprp; probeLastIc = dsp.getInstructionCounter();
			if(probeIpl >= 0 && ipl < 0 && probeMaskUs < 0)
			{
				probeMaskUs = nowUs; probePath.assign(probeRing.begin(), probeRing.end());
				// the instruction just run: its operands as decoded (area, mode, register, address), no program words
				std::ostringstream w;
				const TWord last = probeRing.empty() ? 0 : probeRing.back();
				w << "pc " << hex6(last) << " wrote " << probeLastWrites << " unparsed_total " << decoder0.unparsed << " sr " << hex6(regs.sr.var & 0xffffff) << " ops";
				if(last < OperandDecoder::Limit)
					for(const auto& op : decode(last).ops)
						w << " " << op.area << ":m" << int(op.mode) << ":r" << int(op.r) << ":" << hex6(op.abs) << (op.rd ? ":rd" : "") << (op.wr ? ":wr" : "");
				probeMaskInfo = w.str();
			}
			probeIpl = ipl;
			const int phase = splitUs >= 0 ? (nowUs >= splitUs ? 1 : 0) : (probeMaskUs < 0 ? 0 : 1);   // --split-us wins
			++probeInstr[phase];
			if(phase) ++probeAfterPcs[pc];
			if(phase && probeNext.size() < 40) probeNext.push_back(hex6(pc) + "/sr" + hex6(regs.sr.var & 0xffff) + "/ic" + std::to_string(dsp.getInstructionCounter() - probeMaskIc));
			if(!phase) probeMaskIc = dsp.getInstructionCounter();
			if(probeRing.empty() || probeRing.back() != pc) { probeRing.push_back(pc); if(probeRing.size() > 400) probeRing.pop_front(); }
			if(pc >= OperandDecoder::Limit) return;
			probeLastWrites.clear();
			if(stepLog.is_open())
			{
				stepLog << static_cast<uint64_t>(nowUs) << " " << hex6(pc) << " sr " << hex6(dsp.getSR().var & 0xffffff) << " ic " << dsp.getInstructionCounter() << " sp " << (regs.sp.var & 0xff);
				for(const auto& op : decode(pc).ops)
				{
					if(op.area == 'p') continue;
					const TWord a2 = OperandDecoder::address(op, regs);
					stepLog << " " << (op.rd ? "r" : "") << (op.wr ? "w" : "") << op.area << ":" << hex6(a2);
					if(op.rd && op.area != 'p') stepLog << "=" << hex6(memory.get(op.area == 'x' ? MemArea_X : MemArea_Y, a2));
				}
				stepLog << "\n";
			}
			for(const auto& op : decode(pc).ops)
			{
				const TWord a = OperandDecoder::address(op, regs);
				if(op.wr) probeLastWrites += std::string(1, op.area) + ":" + hex6(a) + " ";
				if(op.rd && op.area != 'p') ++probeReads[(static_cast<uint32_t>(op.area) << 24) | a][phase];
				if(op.wr && a >= 0xfff000) ++probeHigh[std::to_string(phase) + " " + hex6(pc) + " " + op.area + ":" + hex6(a) + (op.mode ? " via_r" + std::to_string(op.r) : "")];
			}
		};

		periphX.setExecCallback([&]() -> uint32_t
		{
			if(inRom) return 64;
			shiRequests();
			if(traceOn) traceStep();
			const double cbUs = tStart + static_cast<double>(dsp.getInstructionCounter()) / mips;
			const bool probing = probeFrom >= 0 && cbUs >= probeFrom && cbUs <= probeTo;
			if(probing) probeStep();
			if(c1) { flushShared(memory, mirror0, c1->dsp, c1->decoder); noteShared(dsp, decoder0, mirror0); }
			const double now = static_cast<double>(dsp.getInstructionCounter());
			// while words wait in the FIFO, come back every instruction so the SHI's requests stay levels
			const bool waiting = (shi.read(SHI::HCSR) >> SHI::HCSR_HRNE) & 1;
			if(waiting) lastFifoBusy = now;
			while(next < feed.size())
			{
				const double due = (feed[next].us - tStart) * mips + holdInstr;
				if(due > now) return traceOn || waiting || probing ? 1u : static_cast<uint32_t>(std::min(4096.0, std::max(1.0, due - now)));
				// --hold-full: the main chip waits on the DSP's HREQ (ready) while the receive FIFO is full, as the
				// recorder's stand-in never made it do: hold the feed and move everything after it later
				if(holdFull && feed[next].frame && ((shi.read(SHI::HCSR) >> SHI::HCSR_HRFF) & 1)) { held = true; return 1u; }
				// --serve: the strobe level (port C pin 8) changes only once core 0 has handled every word before it. Its SHI
				// handler reads the pin after it takes the word from HRX, and on the board the level stays put until then;
				// moving it early turned a data word of the X:2000 table (bit 21 set) into a mode word (16-bit SHI).
				if(serve && feed[next].isByte && feed[next].start && feed[next].command != accCommand &&
				   (waiting || now - lastFifoBusy < levelSettle)) { held = true; ++levelHolds; return 1u; }
				if(held) { holdInstr += now - due; held = false; ++holds; }
				deliver(feed[next++]);
			}
			if(serve) return traceOn || waiting || probing ? 1u : static_cast<uint32_t>(std::min(4096.0, std::max(1.0, serveTarget - now)));
			return traceOn || waiting || probing ? 1u : 4096u;
		});

		// Run until trace time us. watchLo/Hi: note the first PC outside that range (seen between steps).
		TWord watchLo = 1, watchHi = 0; int64_t leftTo = -1;
		bool stalled = false; TWord stallPc = 0;   // a million steps without the instruction count moving
		std::string romLoads;
		uint64_t serveRomEntries = 0;
		auto runUntil = [&](double us)
		{
			uint64_t still = 0, last = dsp.getInstructionCounter();
			while(!stalled && c0Run)
			{
				const auto target = static_cast<uint64_t>(std::max(0.0, us - tStart) * mips);
				serveTarget = static_cast<double>(target);
				const auto now = dsp.getInstructionCounter();
				if(now >= target) break;
				if(now == last) { if(++still > 1000000) { stalled = true; stallPc = dsp.getPC().toWord(); break; } }
				else { still = 0; last = now; }

				// One instruction at a time on the interpreter by default. A lone JIT exec() leaves PC at a block's
				// start when the block ends without a branch (a peripheral write, for one), so a boot loader repeats
				// its first instruction forever; --jit keeps the old, faster path for comparison.
				if(traceOn) traceStep();
				if(probeFrom >= 0) probeStep();
				if(c1) noteShared(dsp, decoder0, mirror0);
				if(useJit) dsp.exec(); else dsp.execInterpreter();
				++steps;
				if(c1)
				{
					flushShared(memory, mirror0, c1->dsp, c1->decoder);
					advanceCore1();
					if(dsp.getInstructionCounter() >= nextSync) { syncWindow(); nextSync = dsp.getInstructionCounter() + static_cast<uint64_t>(1000 * mips); }
				}
				if(dmaLogMs > 0 && dsp.getInstructionCounter() >= nextDmaLog)
				{
					nextDmaLog = dsp.getInstructionCounter() + static_cast<uint64_t>(dmaLogMs * 1000 * mips);
					std::ostringstream w;
					w << "DMALOG " << static_cast<uint64_t>(tStart + static_cast<double>(dsp.getInstructionCounter()) / mips);
					for(int ch = 0; ch < 2; ++ch)
					{
						const TWord base = XIO_DCR0 - 4 * ch;
						w << " ch" << ch << " dsr " << hex6(periphX.read(base + 3, Nop)) << " ddr " << hex6(periphX.read(base + 2, Nop)) << " dco " << hex6(periphX.read(base + 1, Nop));
					}
					if(dmaLog.size() < 2000) dmaLog.push_back(w.str());
				}
				if(snapOut.is_open() && dsp.getInstructionCounter() >= nextSnap) { snapSample(); nextSnap = dsp.getInstructionCounter() + static_cast<uint64_t>(snapMs * 1000 * mips); }
				if(!peeks.empty() && dsp.getInstructionCounter() >= nextPeek) { peekSample(); nextPeek = dsp.getInstructionCounter() + static_cast<uint64_t>(1000 * mips); }
				const TWord pc = dsp.getPC().toWord();
				if(serve && pc >= 0xff0000) { c0Run = false; ++serveRomEntries; break; }   // back in the boot ROM: it takes the next load from the link
				if(romBoot && pc >= 0xff0000)
				{
					// Back in the boot ROM: it reads the next block from the SHI (count, address, words) into P
					// memory and jumps to its address, as it did for the first block.
					if(next + 2 > streamItems || next + 2 + feed[next].word > streamItems) { inRom = true; break; }
					const TWord count = feed[next].word, address = feed[next + 1].word;
					for(TWord n = 0; n < count; ++n) { dsp.memWriteP(address + n, feed[next + 2 + n].word); decoder0.forget(address + n); }
					next += 2 + count;
					dsp.setPC(address);
					tStart = feed[next - 1].us - dsp.getInstructionCounter() / mips;   // the core ran ROM code meanwhile
					romLoads += " [" + std::to_string(count) + " @" + hex6(address) + "]";
					watchLo = 1; watchHi = 0;
					continue;
				}
				if(watchLo <= watchHi && (pc < watchLo || pc > watchHi)) { leftTo = pc; watchHi = 0; watchLo = 1; }
				if((steps & 0x3f) == 0) ++pcHist[pc];
			}
		};

		auto snapshot = [&]()
		{
			std::array<std::vector<TWord>, 3> m;
			for(int a = 0; a < 3; ++a)
			{
				// P also covers the shared RAM (030000-037FFF), which X and Y reach through the same words
				const TWord n = a == MemArea_P ? 0x38000 : 0x30000;
				m[a].resize(n);
				for(TWord i = 0; i < n; ++i) m[a][i] = memory.get(static_cast<EMemArea>(a), i);
			}
			return m;
		};

		// changed addresses per memory, as ranges (runs closer than 16 words merged); addresses only
		auto printChanges = [&](const char* tag, const auto& before, const auto& after)
		{
			for(int a = 0; a < 3; ++a)
			{
				std::vector<std::pair<TWord, TWord>> runs; uint64_t changed = 0;
				for(TWord i = 0; i < before[a].size(); ++i)
				{
					if(before[a][i] == after[a][i]) continue;
					++changed;
					if(!runs.empty() && i - runs.back().second <= 16) runs.back().second = i;
					else runs.push_back({i, i});
				}
				o << tag << " " << "PXY"[a] << " changed " << changed << " ranges " << runs.size();
				for(size_t r = 0; r < runs.size() && r < 12; ++r) o << " " << hex6(runs[r].first) << "-" << hex6(runs[r].second);
				o << "\n";
			}
		};

		// The six DMA channels' registers (configuration: control fields, addresses, counter), and the status register
		auto printDma = [&](const char* tag)
		{
			o << tag << " dstr " << hex6(periphX.read(XIO_DSTR, Nop));
			for(int ch = 0; ch < 6; ++ch)
			{
				const TWord base = XIO_DCR0 - 4 * ch;   // DCR, DCO, DDR, DSR from there up
				const TWord dcr = periphX.read(base, Nop);
				o << " ch" << ch << "{de " << ((dcr >> 23) & 1) << " die " << ((dcr >> 22) & 1) << " dtm " << ((dcr >> 19) & 7)
				  << " drs " << ((dcr >> 11) & 31) << " d3d " << ((dcr >> 10) & 1) << " dam " << hex6((dcr >> 4) & 63)
				  << " dds " << ((dcr >> 2) & 3) << " dss " << (dcr & 3) << " dco " << hex6(periphX.read(base + 1, Nop))
				  << " ddr " << hex6(periphX.read(base + 2, Nop)) << " dsr " << hex6(periphX.read(base + 3, Nop)) << "}";
			}
			o << "\n";
		};

		if(serve)
		{
			// --serve: RhythmDspLink's wire format (tools/rhythm-renode/RhythmDspLink.cs), little endian. Each message is a
			// type byte and the virtual time in ns; 'H' u32 version -> u32; 'P' u8 pin, u8 level; 'B' u8 byte -> u8 byte,
			// u8 flags. Pins: 0 PD0 (strobe, pulsed low before a command transfer), 1 PD9 (core 0 select, low active),
			// 2 PD8 (core 1 select), 3 PD6 (the DSP's reset, low active).
			const int ls = socket(AF_INET, SOCK_STREAM, 0);
			const int one = 1;
			setsockopt(ls, SOL_SOCKET, SO_REUSEADDR, &one, sizeof(one));
			sockaddr_in sa{};
			sa.sin_family = AF_INET; sa.sin_port = htons(static_cast<uint16_t>(servePort)); sa.sin_addr.s_addr = htonl(INADDR_LOOPBACK);
			if(bind(ls, reinterpret_cast<sockaddr*>(&sa), sizeof(sa)) || listen(ls, 1)) throw std::runtime_error("--serve: cannot listen on port " + std::to_string(servePort));
			std::cerr << "rhythm-dsp: serving on 127.0.0.1:" << servePort << std::endl;
			const int cs = accept(ls, nullptr, nullptr);
			close(ls);
			if(cs < 0) throw std::runtime_error("--serve: accept failed");
			setsockopt(cs, IPPROTO_TCP, TCP_NODELAY, &one, sizeof(one));
			std::vector<uint8_t> inBuf(1 << 16); size_t inPos = 0, inLen = 0;
			auto readN = [&](uint8_t* dst, size_t n) -> bool
			{
				while(n)
				{
					if(inPos == inLen)
					{
						const ssize_t r = recv(cs, inBuf.data(), inBuf.size(), 0);
						if(r <= 0) return false;
						inPos = 0; inLen = static_cast<size_t>(r);
					}
					const size_t k = std::min(n, inLen - inPos);
					std::copy(inBuf.begin() + inPos, inBuf.begin() + inPos + k, dst);
					inPos += k; dst += k; n -= k;
				}
				return true;
			};
			auto sendAll = [&](const uint8_t* b, size_t n) { while(n) { const ssize_t w = send(cs, b, n, 0); if(w <= 0) return; b += w; n -= static_cast<size_t>(w); } };

			bool pin[4] = {false, true, true, true};   // as RhythmDspLink.cs starts them: PD0 low, selects and reset high
			bool cmdPending = false, xferCmd = false;
			int xferCore = -1;                       // the core selected for the transfer in progress
			std::vector<TWord> romWords[2];          // a core waiting in the boot ROM: the words of its next load so far
			TWord romAcc[2] = {0, 0}; int romN[2] = {0, 0};
			TWord c1Acc = 0; int c1N = 0;
			TWord txSnap = 0;                        // the word the SHI shift register was loaded with at this word's start
			bool xferFirst = false; int wpos = 0, wsize = 3; uint64_t modeWaits = 0, replyWaits = 0, replyTimeouts = 0; double replyWaitMax = 0;   // core 0: the transfer's first byte; the byte's place in its word
			uint64_t romSkipped = 0;
			uint64_t loadsAtReset0 = 0;
			uint64_t lateStrobes = 0, midStrobes = 0, msgs = 0, bytesIn = 0, resets = 0, loads0 = 0, loads1 = 0, cmdXfers = 0, xfers = 0, unselected = 0;
			std::string loadLog;
			double tFirst = -1, tNow = 0; double nextProgress = 0;
			double linkOffset = 0; const double linkSlackUs = 1000;   // DSP time minus link time (see the header below)
			double tWire = 0; const double byteUs = 8e6 / spiHz;   // the wire time of the last byte
			auto romByte = [&](int core, uint8_t b, double tUs)
			{
				romAcc[core] = (romAcc[core] << 8) | b;
				if(++romN[core] < 3) return;
				romWords[core].push_back(romAcc[core] & 0xffffff);
				romAcc[core] = 0; romN[core] = 0;
				auto& w = romWords[core];
				// a load is count, address, words, with a P address below 0x10000 (as dsp_trace.py extract checks)
				while(w.size() >= 2 && (w[0] == 0 || w[0] > 0x10000 || w[1] >= 0x10000)) { w.erase(w.begin()); ++romSkipped; }
				if(w.size() < 2 || w.size() < 2 + static_cast<size_t>(w[0])) return;
				// the ROM has the whole load: into P memory, then it jumps there as an SPI slave with 24-bit words
				const TWord count = w[0], address = w[1];
				if(core == 0)
				{
					for(TWord k = 0; k < count; ++k) { dsp.memWriteP(address + k, w[2 + k]); decoder0.forget(address + k); }
					dsp.setPC(address);
					// the ROM sets the SHI up for its first load after a reset; a later load (the program jumped back into the
					// ROM) finds the SHI as the program left it, as with --rom-boot
					if(loads0 == loadsAtReset0) shi.write(SHI::HCSR, (1 << SHI::HCSR_HEN) | (1 << SHI::HCSR_HM1));
					tStart = tUs - static_cast<double>(dsp.getInstructionCounter()) / mips;
					c0Run = true; ++loads0;
				}
				else
				{
					for(TWord k = 0; k < count; ++k) { c1->dsp.memWriteP(address + k, w[2 + k]); c1->decoder.forget(address + k); }
					c1->dsp.setPC(address);
					c1->periphX.getSHI().write(SHI::HCSR, (1 << SHI::HCSR_HEN) | (1 << SHI::HCSR_HM1));
					tStart1 = tUs - static_cast<double>(c1->dsp.getInstructionCounter()) / mips;
					feed1.clear(); next1 = 0; c1Acc = 0; c1N = 0;
					c1Run = true; c1Hold = true; ++loads1;
				}
				std::cerr << "serve load core" << core << " count " << count << " address " << hex6(address) << " t_us " << static_cast<uint64_t>(tUs) << " skipped_words " << romSkipped << std::endl;
				if(loadLog.size() < 2000) loadLog += " core" + std::to_string(core) + "[" + std::to_string(count) + " @" + hex6(address) + " " + std::to_string(static_cast<uint64_t>(tUs)) + "us]";
				w.clear();
			};
			auto resetCores = [&]()
			{
				// the reset holds both cores; each boots again from its next load (memory keeps its contents)
				++resets;
				// dsp56300's resetHW also zeroes the instruction counter, which the harness keeps time by: put it back
				for(DSP* d : {&dsp, &c1->dsp})
				{
					if(!serveReset) break;
					uint64_t ic = d->getInstructionCounter();
					d->resetHW();
					while(ic) { const TWord k = static_cast<TWord>(std::min<uint64_t>(ic, 0x40000000)); d->fastForward(k, k); ic -= k; }
				}
				c0Run = c1Run = c1Hold = false;
				loadsAtReset0 = loads0;
				for(int c = 0; c < 2; ++c) { romWords[c].clear(); romAcc[c] = 0; romN[c] = 0; }
			};
			uint64_t ticks = 0, readyWaits = 0, readyTimeouts = 0; double readyWaitUs = 0, readyWaitMax = 0;
			for(;;)
			{
				uint8_t hdr[9];
				if(!readN(hdr, 9)) break;
				uint64_t ns = 0;
				for(int k = 7; k >= 0; --k) ns = (ns << 8) | hdr[1 + k];
				// The link's clock, plus the time the DSP has been run ahead of it: a ready-pin wait or a drain runs core 0 on
				// while the main chip sits blocked on its 'B' reply with its clock stopped. On the board the main chip would
				// have waited that long too, so its later messages are taken as that much later, and the DSP keeps running
				// beside them instead of standing still until the link catches up.
				{
					const double raw = static_cast<double>(ns) / 1000.0;
					const double dspNow = tStart + static_cast<double>(dsp.getInstructionCounter()) / mips;
					if(c0Run && dspNow > raw + linkOffset + linkSlackUs)
					{
						linkOffset = dspNow - raw;
						o << "LINK_OFFSET link_us " << static_cast<uint64_t>(raw) << " offset_us " << static_cast<uint64_t>(linkOffset) << "\n";
					}
					tNow = raw + linkOffset;
				}
				if(tFirst < 0) tFirst = tNow;
				++msgs;
				// first bring both cores up to this moment (or the wire time, if bytes are still on the wire)
				if(c0Run) runUntil(std::max(tNow, tWire) + holdInstr / mips);
				for(auto& pk : pokesAt)
					if(!pk.done && c0Run && tNow >= pk.us)
					{
						dsp.memWrite(pk.area == 'y' ? MemArea_Y : pk.area == 'p' ? MemArea_P : MemArea_X, pk.addr, pk.value);
						pk.done = true;
						std::cerr << "POKE t_us " << static_cast<uint64_t>(tNow) << " " << pk.area << ":" << hex6(pk.addr) << "=" << hex6(pk.value) << std::endl;
					}
				if(tNow >= nextProgress)
				{
					// progress on stderr every 10 ms of virtual time: where both cores are
					nextProgress = tNow + 10000;
					std::cerr << "serve t_us " << static_cast<uint64_t>(tNow) << " msgs " << msgs << " core0 " << (c0Run ? "run" : "rom") << " pc " << hex6(dsp.getPC().toWord())
					          << " t0 " << static_cast<uint64_t>(tStart + static_cast<double>(dsp.getInstructionCounter()) / mips) << " core1 " << (c1Run ? "run" : "rom") << " pc " << hex6(c1->dsp.getPC().toWord())
					          << " loads " << loads0 << "/" << loads1 << " resets " << resets << (stalled ? " STALLED" : "")
					          << " iprp " << hex6(periphX.read(0xfffffe, Nop)) << " hcsr " << hex6(shi.read(SHI::HCSR)) << " imask " << ((dsp.readRegs().sr.var >> 8) & 3)
					          << " icc0 r/w";
					for(int r = 0; r < 12; ++r) if(icc.reads[0][r] || icc.writes[0][r]) std::cerr << " " << r << "=" << icc.reads[0][r] << "/" << icc.writes[0][r];
					std::cerr << " icc1 r/w";
					for(int r = 0; r < 12; ++r) if(icc.reads[1][r] || icc.writes[1][r]) std::cerr << " " << r << "=" << icc.reads[1][r] << "/" << icc.writes[1][r];
					std::cerr << " c1hold " << c1Hold << " feed1 " << next1 << "/" << feed1.size() << " esai_tx " << esaiTx << std::endl;
				}
				if(hdr[0] == 'T')
				{
					// time tick: no payload, no answer; both cores were brought up to this moment above
					++ticks;
				}
				else if(hdr[0] == 'H')
				{
					uint8_t v[4];
					if(!readN(v, 4)) break;
					const uint8_t r[4] = {1, 0, 0, 0};
					sendAll(r, 4);
				}
				else if(hdr[0] == 'P')
				{
					uint8_t pv[2];
					if(!readN(pv, 2)) break;
					const int n = pv[0]; const bool level = pv[1] != 0;
					if(n < 0 || n > 3) continue;
					const bool was = pin[n];
					pin[n] = level;
					// PD0 rises right before every command transfer and falls right after it (read off the live trace at the
					// table write after the program load: rise, command, fall, data words). Reads come back to back, so taking
					// the falling edge looked right there but put the flag on the word after a write command.
					if(n == 0 && !was && level) { cmdPending = true; if(xferCore >= 0 && !xferFirst) ++midStrobes; }
					if(n == 3 && was && !level) resetCores();
					if((n == 1 || n == 2) && was && !level)
					{
						// a transfer starts: its core, whether the strobe came before it (port C pin 8 for its whole length)
						xferCore = n == 1 ? 0 : 1;
						xferCmd = cmdPending; cmdPending = false;
						++xfers; if(xferCmd) ++cmdXfers;
						xferFirst = true; wpos = 0;   // the transfer's first byte resets the word and carries its command flag
						if(xferCore == 1) { c1Acc = 0; c1N = 0; }
						romAcc[xferCore] = 0; romN[xferCore] = 0;   // a load's words start at a transfer's first byte
					}
					if((n == 1 || n == 2) && !was && level && xferCore == (n == 1 ? 0 : 1)) xferCore = -1;
				}
				else if(hdr[0] == 'B')
				{
					uint8_t b;
					if(!readN(&b, 1)) break;
					++bytesIn;
					uint8_t reply = 0;
					if(xferCore < 0) ++unselected;
					else if(xferCore == 0 && !c0Run) romByte(0, b, tNow);
					else if(xferCore == 1 && !c1Run) romByte(1, b, tNow);
					else if(xferCore == 0 && false)
					{
						// Renode clocks SPI bytes faster than the wire: as with --bytes, each byte takes at least 8 SPI clocks after
						// the one before, across transfers too (with less, the SHI handler takes another branch for the same reads).
						// The DSP's clock then runs ahead of the main chip's during long bursts.
						// The reply word is what HTX holds when the word ends (as --bytes measured it): run the core to then.
						tWire = std::max(tNow, tWire + byteUs);
						const TWord hm = (shi.read(SHI::HCSR) >> SHI::HCSR_HM0) & 3;
						const int size = hm == 0 ? 1 : hm == 1 ? 2 : 3;
						if(accN == 0)
						{
							runUntil(tWire + (size - 1) * byteUs);
							const bool en = (shi.read(SHI::HCSR) >> SHI::HCSR_HEN) & 1;
							txSnap = en ? shi.peekTx() : 0;
						}
						else runUntil(tWire);
						reply = static_cast<uint8_t>(txSnap >> (16 - 8 * accN));
						deliver({tWire, b, xferCmd, true, true, false});
					}
					else if(xferCore == 0)
					{
						// Through the same feed as --bytes, so the exec callback delivers each byte at its wire time inside the
						// instruction running then (DO loops included). Renode clocks bytes faster than the wire: each byte takes
						// at least 8 SPI clocks after the one before, across transfers too (with less, the SHI handler takes another
						// branch for the same reads), so the DSP's clock runs ahead of the main chip's during long bursts.
						tWire = std::max(tNow, tWire + byteUs);
						if(wpos == 0)
						{
							// the reply word is what HTX holds when this word ends, as --bytes measured it
							const TWord hm = (shi.read(SHI::HCSR) >> SHI::HCSR_HM0) & 3;
							wsize = hm == 0 ? 1 : hm == 1 ? 2 : 3;
							// words held while the FIFO was full (holdInstr) come later in the DSP's time; run on until every
							// byte before this word is in, so the reply is the one the DSP gives after them
							runUntil(tWire + (wsize - 1) * byteUs + holdInstr / mips);
							for(int k = 0; k < 200000 && next < feed.size() && !stalled; ++k)
								runUntil(tStart + static_cast<double>(dsp.getInstructionCounter()) / mips + 1);
							// the ready pin (HREQ): the main chip waits on it as it enters and leaves bulk mode (ARR o1wait.c, sites
							// 6 to 10), so a transfer starts only once core 0 has switched the SHI to the word size it was asked for.
							// Without it the read after leaving bulk mode went in as 16-bit words and came back as noise.
							// the ready pin: core 0's SHI handler raises port C pin 9 when a mode word comes in, and its main loop drops it
							// once it has set the SHI's word size; the main chip holds the next transfer until it falls
							// A mode word the core has not applied yet holds the next word too, inside a transfer as well: a bulk
							// upload sends its 16-bit mode word and the data under one select, so without this the data went in
							// as 24-bit words while core 0's main loop had not yet switched the SHI, it switched later, and the
							// read after the leave-bulk word went in as 16-bit words (0B:71D5 read 0, so the main chip saw slot 0
							// start recording mid-song). pc9 rises only once the SHI handler runs, so it cannot cover this alone.
							auto modeHeld = [&] { return modeWant >= 0 && static_cast<int>((shi.read(SHI::HCSR) >> SHI::HCSR_HM0) & 3) != modeWant; };
							const bool atStart = xferFirst;
							auto readyHeld = [&] { return (atStart && ((periphX.getPortC().dspRead() >> 9) & 1)) || modeHeld(); };
							if(readyMode == "pc9" && readyHeld())
							{
								++readyWaits;
								if(modeHeld()) ++modeWaits;
								const double t0 = tStart + static_cast<double>(dsp.getInstructionCounter()) / mips;
								for(int k = 0; k < readyCapUs && !stalled && readyHeld(); ++k)
									runUntil(tStart + static_cast<double>(dsp.getInstructionCounter()) / mips + 1);
								const double w = tStart + static_cast<double>(dsp.getInstructionCounter()) / mips - t0;
								readyWaitUs += w; readyWaitMax = std::max(readyWaitMax, w);
								if(readyHeld())
								{
									++readyTimeouts;
									o << "READY_TIMEOUT us " << static_cast<uint64_t>(tNow) << " pc9 hm " << ((shi.read(SHI::HCSR) >> SHI::HCSR_HM0) & 3) << " pc " << hex6(dsp.getPC().toWord()) << "\n";
								}
								tWire = std::max(tWire, t0 + w);
							}
							if(xferFirst && readyMode == "mode" && modeWant >= 0 && static_cast<int>((shi.read(SHI::HCSR) >> SHI::HCSR_HM0) & 3) != modeWant)
							{
								++readyWaits;
								const double t0 = tStart + static_cast<double>(dsp.getInstructionCounter()) / mips;
								for(int k = 0; k < readyCapUs && !stalled && static_cast<int>((shi.read(SHI::HCSR) >> SHI::HCSR_HM0) & 3) != modeWant; ++k)
									runUntil(tStart + static_cast<double>(dsp.getInstructionCounter()) / mips + 1);
								const double w = tStart + static_cast<double>(dsp.getInstructionCounter()) / mips - t0;
								readyWaitUs += w; readyWaitMax = std::max(readyWaitMax, w);
								if(static_cast<int>((shi.read(SHI::HCSR) >> SHI::HCSR_HM0) & 3) != modeWant)
								{
									++readyTimeouts;
									o << "READY_TIMEOUT us " << static_cast<uint64_t>(tNow) << " want " << modeWant << " hm " << ((shi.read(SHI::HCSR) >> SHI::HCSR_HM0) & 3) << " pc " << hex6(dsp.getPC().toWord()) << " last_commands";
									for(size_t q = lastCmdAt > 8 ? lastCmdAt - 8 : 0; q < lastCmdAt; ++q)
										o << " " << static_cast<uint64_t>(lastCmds[q % 8].us) << ":" << hex6(lastCmds[q % 8].word) << "/hm" << lastCmds[q % 8].hm;
									o << "\n";
								}
								tWire = std::max(tWire, t0 + w);
							}
							{ const TWord hm2 = (shi.read(SHI::HCSR) >> SHI::HCSR_HM0) & 3; wsize = hm2 == 0 ? 1 : hm2 == 1 ? 2 : 3; }
							// The word after a read command carries the answer: hold it until core 0's SHI handler has written HTX
							// (HTDE clear). Taken earlier, while a long interrupt kept the handler waiting, the reply was the last
							// word sent again: 0B:71D5 read 0 (the 00:802F answer before it), so the main chip saw slot 0 start
							// recording, though the DSP itself answered 0x80 when the word went in.
							if(pendingRead >= 0 && ((shi.read(SHI::HCSR) >> SHI::HCSR_HTDE) & 1))
							{
								++replyWaits;
								const double t0 = tStart + static_cast<double>(dsp.getInstructionCounter()) / mips;
								for(int k = 0; k < readyCapUs && !stalled && ((shi.read(SHI::HCSR) >> SHI::HCSR_HTDE) & 1); ++k)
									runUntil(tStart + static_cast<double>(dsp.getInstructionCounter()) / mips + 1);
								const double w = tStart + static_cast<double>(dsp.getInstructionCounter()) / mips - t0;
								replyWaitMax = std::max(replyWaitMax, w);
								if((shi.read(SHI::HCSR) >> SHI::HCSR_HTDE) & 1) ++replyTimeouts;
								tWire = std::max(tWire, t0 + w);
							}
							const bool en = (shi.read(SHI::HCSR) >> SHI::HCSR_HEN) & 1;
							txSnap = en ? shi.peekTx() : 0;
						}
						reply = static_cast<uint8_t>(txSnap >> (16 - 8 * wpos));
						wpos = (wpos + 1) % wsize;
						// the strobe can come after the select falls (the table write before boot status, for one): a pulse
						// before the transfer's first byte still marks it a command
						if(xferFirst && cmdPending) { xferCmd = true; cmdPending = false; ++cmdXfers; ++lateStrobes; }
						feed.push_back({tWire, b, xferCmd, true, true, xferFirst});
						xferFirst = false;
					}
					else
					{
						// core 1 after its loader: 24-bit words into its SHI in time order
						auto& s1 = c1->periphX.getSHI();
						if(c1N == 0) txSnap = s1.peekTx();
						reply = static_cast<uint8_t>(txSnap >> (16 - 8 * c1N));
						c1Acc = (c1Acc << 8) | b;
						tWire = std::max(tNow, tWire + byteUs);
						if(++c1N == 3) { feed1.emplace_back(tWire, c1Acc & 0xffffff); c1Acc = 0; c1N = 0; }
					}
					const uint8_t r[2] = {reply, 0};    // flags bit 0: the ready pin (PA15) low, ready
					sendAll(r, 2);
				}
				else throw std::runtime_error("--serve: unknown message type " + std::to_string(hdr[0]));
			}
			close(cs);
			o << "SERVE messages " << msgs << " ticks " << ticks << " ready_waits " << readyWaits << " mode_waits " << modeWaits << " reply_waits " << replyWaits << " reply_wait_max_us " << static_cast<uint64_t>(replyWaitMax) << " reply_timeouts " << replyTimeouts << " ready_wait_us " << static_cast<uint64_t>(readyWaitUs) << " ready_wait_max_us " << static_cast<uint64_t>(readyWaitMax) << " ready_timeouts " << readyTimeouts << " bytes " << bytesIn << " transfers " << xfers << " command_transfers " << cmdXfers << " level_holds " << levelHolds << " late_strobes " << lateStrobes << " mid_strobes " << midStrobes
			  << " unselected_bytes " << unselected << " resets " << resets << " loads core0 " << loads0 << " core1 " << loads1
			  << " rom_entries " << serveRomEntries << " first_us " << static_cast<uint64_t>(tFirst) << " last_us " << static_cast<uint64_t>(tNow) << " link_offset_us " << static_cast<uint64_t>(linkOffset) << "\n";
			o << "SERVE_LOADS" << loadLog << "\n";
			frames.push_back({tNow, false, 0});
			frames.push_back({tNow, false, 0});
		}

		double tEnd = tStart;
		if(romBoot)
		{
			// The ROM's SHI state for an SPI slave boot: enabled (HEN), SPI (HI2C 0), slave (HMST 0), 24-bit words
			// (HM 10), one-word receive FIFO; HCKR stays at reset. The loader reads HRX itself.
			shi.write(SHI::HCSR, (1 << SHI::HCSR_HEN) | (1 << SHI::HCSR_HM1));
			const auto before = snapshot();
			watchLo = blocks.front().address; watchHi = blocks.front().address + blocks.front().count - 1;
			const double tLast = times.back();
			runUntil(tLast + 1000);   // the whole stream, then 1 ms for the loader to finish and jump
			if((shi.read(SHI::HCSR) >> SHI::HCSR_HRNE) & 1) ++unread;
			if(!romLoads.empty()) o << "ROM_LOADS" << romLoads << "\n";
			o << "LOADER words_fed " << std::min(next, streamItems) << "/" << streamItems << " left_unread " << unread
			  << " hroe " << ((shi.read(SHI::HCSR) >> SHI::HCSR_HROE) & 1)
			  << " left_loader_to " << (leftTo < 0 ? std::string("never") : hex6(static_cast<TWord>(leftTo)))
			  << " pc_after_1ms " << hex6(dsp.getPC().toWord()) << (inRom ? " (waiting in the boot ROM)" : "") << "\n";
			printChanges("WROTE", before, snapshot());
			o.flush();
			tEnd = tLast + 1000;
		}

		if(frames.empty())
		{
			if(trace) startTrace();
			runUntil(tEnd + runUs);
			traceOn = false;
		}
		else
		{
			o << "SETTLE first_frame_after_start_us " << (frames.front().us - tStart) << "\n";
			runUntil(frames.front().us - 1);
			const auto beforeFrames = snapshot();
			printDma("DMA_AT_FIRST_FRAME");
			for(auto& pk : peeks) pk.atFirst = peekRead(pk);
			if(trace) startTrace();
			runUntil(frames.back().us + 100);
			// --hold-full: keep going while the held feed drains, at most --hold-max-us longer
			for(double extra = 0; holdFull && next < feed.size() && extra < holdMaxUs && !stalled; extra += 1000)
				runUntil(frames.back().us + 100 + extra + 1000);
			traceOn = false;
			printDma("DMA_AT_END");
			for(auto& pk : peeks)
			{
				const auto end = peekRead(pk);
				o << "PEEK " << pk.name << ":" << hex6(pk.addr) << " n " << pk.count << " at_first_frame";
				for(const TWord w : pk.atFirst) o << " " << hex6(w);
				o << " at_end";
				for(const TWord w : end) o << " " << hex6(w);
				o << " changes_sampled_per_ms " << pk.changes << "\n";
			}
			for(const auto& spec : dumpSpecs)
			{
				// A:ADDR:N:FILE, the words at the end as big-endian 24-bit, for checks on the owner's computer only
				const auto c1 = spec.find(':', 2), c2 = spec.find(':', c1 + 1);
				const char an = static_cast<char>(std::tolower(spec.at(0)));
				const EMemArea area = an == 'x' ? MemArea_X : an == 'y' ? MemArea_Y : MemArea_P;
				const TWord addr = static_cast<TWord>(std::stoul(spec.substr(2, c1 - 2), nullptr, 16));
				const TWord n = static_cast<TWord>(std::stoul(spec.substr(c1 + 1, c2 - c1 - 1)));
				std::ofstream df(spec.substr(c2 + 1), std::ios::binary);
				uint64_t nonzero = 0;
				for(TWord i = 0; i < n; ++i)
				{
					const TWord w = memory.get(area, addr + i);
					if(w) ++nonzero;
					const char b[3] = {static_cast<char>(w >> 16), static_cast<char>(w >> 8), static_cast<char>(w)};
					df.write(b, 3);
				}
				o << "DUMP " << an << ":" << hex6(addr) << " n " << n << " nonzero " << nonzero << "\n";
			}
			if(snapOut.is_open()) for(const auto& w : icc.log) snapOut << w << "\n";
			for(const auto& w : watchLog) o << w << "\n";
			for(const auto& w : c1AtLog) o << w << "\n";
			if(watchDropped) o << "WATCH dropped " << watchDropped << "\n";
			{
				const auto afterFrames = snapshot();
				printChanges("FRAMES_CHANGED", beforeFrames, afterFrames);
				o << "X000FFF before_frames " << (beforeFrames[MemArea_X][0xfff] ? "nonzero" : "zero") << " after "
				  << (afterFrames[MemArea_X][0xfff] ? "nonzero" : "zero") << "\n";
			}
			if(!bytesPath.empty())
				o << "BYTES words_8bit " << wordsBySize[1] << " words_16bit " << wordsBySize[2] << " words_24bit " << wordsBySize[3]
				  << " fifo_full_drops " << fifoFullDrops << " partial_bytes_dropped " << partialBytes << " transfers " << (frames.size() - 1) << "\n";
			o << "HOLDS " << holds << " held_us " << holdInstr / mips << " feed_left " << (feed.size() - next) << "\n";
			if(!afterOffPcs.empty())
			{
				std::vector<std::pair<uint64_t, TWord>> v;
				for(const auto& kv : afterOffPcs) v.push_back({kv.second, kv.first});
				std::sort(v.rbegin(), v.rend());
				o << "AFTER_SHI_MASKED distinct " << v.size() << " top";
				for(size_t i = 0; i < v.size() && i < 16; ++i) o << " " << hex6(v[i].second) << "=" << v[i].first;
				o << "\n";
			}
			if(probeFrom >= 0)
			{
				o << "PROBE window " << probeFrom << "-" << probeTo << " instructions_before " << probeInstr[0] << " after " << probeInstr[1]
				  << " masked_at_us " << probeMaskUs << "\n";
				o << "PROBE_MASK_STEP " << probeMaskInfo << "\n";
				o << "PROBE_IPRP";
				for(const auto& l : probeIprpLog) o << " [" << l << "]";
				o << "\n";
				o << "PROBE_AFTER_MASK (pc/sr/instructions since the masking step)";
				for(const auto& n : probeNext) o << " " << n;
				o << "\n";
				// the path to the mask as runs of consecutive addresses
				o << "PROBE_PATH";
				for(size_t i = 0; i < probePath.size();)
				{
					size_t j = i;
					while(j + 1 < probePath.size() && probePath[j + 1] >= probePath[j] && probePath[j + 1] <= probePath[j] + 2) ++j;
					o << " " << hex6(probePath[i]) << (j > i ? "-" + hex6(probePath[j]) : std::string());
					i = j + 1;
				}
				o << "\n";
				std::vector<std::pair<uint64_t, TWord>> v;
				for(const auto& kv : probeAfterPcs) v.push_back({kv.second, kv.first});
				std::sort(v.rbegin(), v.rend());
				o << "PROBE_AFTER_PCS distinct " << v.size() << " top";
				for(size_t i = 0; i < v.size() && i < 40; ++i) o << " " << hex6(v[i].second) << "=" << v[i].first;
				o << "\n";
				// data reads after the mask, most read first, with the count before it (per million instructions)
				std::vector<std::pair<uint64_t, uint32_t>> rv;
				for(const auto& kv : probeReads) if(kv.second[1]) rv.push_back({kv.second[1], kv.first});
				std::sort(rv.rbegin(), rv.rend());
				o << "PROBE_READS_AFTER (area:address after/before per M instructions)";
				for(size_t i = 0; i < rv.size() && i < 40; ++i)
				{
					const auto& c = probeReads[rv[i].second];
					o << " " << static_cast<char>(rv[i].second >> 24) << ":" << hex6(rv[i].second & 0xffffff) << "="
					  << (probeInstr[1] ? c[1] * 1000000 / probeInstr[1] : 0) << "/" << (probeInstr[0] ? c[0] * 1000000 / probeInstr[0] : 0);
				}
				o << "\n";
				// reads of external memory (0x040000 and up), by 4K page, before and after
				{
					std::map<uint32_t, std::array<uint64_t, 2>> ext;
					for(const auto& kv : probeReads)
						if((kv.first & 0xffffff) >= 0x40000 && (kv.first & 0xffffff) < 0xfff000)
						{
							auto& e = ext[(kv.first & 0xff000000) | ((kv.first & 0xffffff) >> 12)];
							e[0] += kv.second[0]; e[1] += kv.second[1];
						}
					o << "PROBE_EXT_READS (area:page=before/after)";
					for(const auto& kv : ext) o << " " << static_cast<char>(kv.first >> 24) << ":" << hex6((kv.first & 0xffffff) << 12) << "=" << kv.second[0] << "/" << kv.second[1];
					o << "\n";
				}
				// every instruction in core 0's program that names HCSR, IPRP or IPRC, by a linear decode of P
				o << "PROBE_PERIPH_WRITES (phase 0 before the mask, 1 after; pc area:address [via rN] =count)";
				for(const auto& kv : probeHigh) o << " [" << kv.first << "]=" << kv.second;
				o << "\n";
				o << "PROBE_VECTOR_TARGETS";
				{
					std::string t; static const std::regex tgt("(?:\\$|func_)([0-9a-f]+)\\s*$");
					for(TWord slot = 0; slot < 0x100; slot += 2)
					{
						traceDisasm.disassemble(t, memory.get(MemArea_P, slot), memory.get(MemArea_P, slot + 1), 0, 0, slot);
						std::smatch m;
						if((t.rfind("jsr", 0) == 0 || t.rfind("jmp", 0) == 0) && std::regex_search(t, m, tgt)) o << " " << hex6(slot) << "->" << m[1].str();
						else if(memory.get(MemArea_P, slot) || memory.get(MemArea_P, slot + 1)) o << " " << hex6(slot) << "->fast";
					}
				}
				o << "\n";
				o << "PROBE_SHI_REFS";
				std::string text;
				for(TWord pc = 0; pc < 0x4000;)
				{
					const uint32_t len = std::max<uint32_t>(1, traceDisasm.disassemble(text, memory.get(MemArea_P, pc), memory.get(MemArea_P, pc + 1), 0, 0, pc));
					for(const auto& reg : {std::make_pair("$ffff91", "hcsr"), std::make_pair("$fffffe", "iprp"), std::make_pair("$ffffff", "iprc")})
					{
						const auto at = text.find(reg.first);
						if(at == std::string::npos) continue;
						const std::string mn = text.substr(0, text.find(' '));
						std::string kind = at > 0 && text[at - 3] == ',' ? "w" : "r";
						if(mn == "bset" || mn == "bclr" || mn == "bchg") kind = mn.substr(1) ;
						else if(mn.size() > 3 && (mn.find("set") != std::string::npos || mn.find("clr") != std::string::npos)) kind = "test";
						std::smatch m; static const std::regex bit("#([0-9]+)");
						std::string b; if(kind != "w" && kind != "r" && std::regex_search(text, m, bit)) b = m[1].str();
						o << " " << hex6(pc) << ":" << reg.second << ":" << kind << (b.empty() ? "" : ":" + b);
					}
					pc += len;
				}
				o << "\n";
			}
			for(const auto& fr : flowRanges)
			{
				// structure only: address, kind, branch target, tested or written data address and bit
				o << "FLOW " << hex6(fr.first) << "-" << hex6(fr.second);
				std::string t;
				static const std::regex tgt("(?:\\$|func_)([0-9a-f]+)\\s*$");
				static const std::regex addr("([xyl]):(?:<<|<|>)?\\$([0-9a-f]+)");
				static const std::regex bit("#([0-9]+)");
				for(TWord pc = fr.first; pc <= fr.second;)
				{
					const uint32_t len = std::max<uint32_t>(1, traceDisasm.disassemble(t, memory.get(MemArea_P, pc), memory.get(MemArea_P, pc + 1), 0, 0, pc));
					const std::string mn = t.substr(0, t.find(' '));
					std::string kind;
					const bool bitBranch = mn == "jset" || mn == "jclr" || mn == "brset" || mn == "brclr" || mn == "jsset" || mn == "jsclr" || mn == "bsset" || mn == "bsclr";
					if(bitBranch) kind = std::string(mn.find("set") != std::string::npos ? "if_bit_set" : "if_bit_clr") + (mn[0] == 'j' && mn[1] == 's' || mn[0] == 'b' && mn[1] == 's' ? "_call" : "_jump");
					else if(mn == "rti" || mn == "rts") kind = mn;
					else if(mn == "jmp" || mn == "bra") kind = "jump";
					else if(mn == "jsr" || mn == "bsr") kind = "call";
					else if(mn.size() >= 3 && (mn[0] == 'j' || mn[0] == 'b') && mn != "bset" && mn != "bclr" && mn != "bchg" && mn != "btst") kind = "cond_" + mn.substr(1);
					else if(mn == "do" || mn == "dor" || mn == "rep") kind = "loop";
					else if(mn == "bset" || mn == "bclr" || mn == "btst" || mn == "bchg") kind = mn;
					std::smatch m;
					std::string extra;
					if(std::regex_search(t, m, addr)) extra += " " + m[1].str() + ":" + m[2].str();
					if((bitBranch || mn == "bset" || mn == "bclr" || mn == "btst" || mn == "bchg") && std::regex_search(t, m, bit)) extra += " bit" + m[1].str();
					if(!kind.empty() && kind != "bset" && kind != "bclr" && kind != "btst" && kind != "bchg" && kind != "rti" && kind != "rts" && kind != "loop" && std::regex_search(t, m, tgt)) extra += " ->" + m[1].str();
					if(!kind.empty()) o << " [" << hex6(pc) << " " << kind << extra << "]";
					else if(t.find("fffffe") != std::string::npos || t.find("ffff91") != std::string::npos) o << " [" << hex6(pc) << " touches" << extra << "]";
					pc += len;
				}
				o << "\n";
			}
			for(const auto& l : dmaLog) o << l << "\n";
			o << "OVERRUNS";
			for(const auto& kv : overrunBins) o << " " << kv.first << "=" << kv.second;
			o << "\n";
			o << "SHI overruns " << overruns << " dma_requests " << dmaShiRequests << " level_interrupts " << levelInterrupts << "\n";
			o << "FRAMES sent " << sent << "/" << frames.size() << " shi_enabled " << shi.isEnabled()
			  << " unread_when_next_came " << framesUnread << " hroe " << ((shi.read(SHI::HCSR) >> SHI::HCSR_HROE) & 1)
			  << " hcsr_control " << hex6(shi.read(SHI::HCSR) & 0x3fff) << "\n";
			for(const auto& r : replies)
			{
				o << "READ " << r.first;
				for(const auto& v : r.second) o << " " << v.first << "x" << v.second;
				o << "\n";
			}
		}
		TReg24 iprcReg; dsp.readReg(Reg_IPRC, iprcReg); const TWord iprc = iprcReg.var;
		o << "STROBE " << strobe << " raised " << strobeRaised << " refused " << strobeRefused
		  << " iprc_irq_fields ial " << (iprc & 7) << " ibl " << ((iprc >> 3) & 7) << " icl " << ((iprc >> 6) & 7)
		  << " idl " << ((iprc >> 9) & 7) << "\n";
		if(trace)
		{
			size_t htxSites = 0;
			for(TWord pc = 0; pc < 0x38000; ++pc)
				if(memory.get(MemArea_P, pc) && decode(pc).writesHtx) ++htxSites;
			o << "TRACE instructions_seen " << traced << " at_mask0 " << atMask[0] << " mask1 " << atMask[1] << " mask2 "
			  << atMask[2] << " mask3 " << atMask[3] << " memory_operands " << operandsSeen << " unparsed_operands " << unparsedOperands << "\n";
			o << "HANDLER_ENTRIES";
			for(const auto& st : slotTargets) o << " " << std::hex << st.first << std::dec << "=" << taken[st.first];
			o << "\n";
			for(int h = 0; h < 2; ++h)
			{
				// where each context writes, by 4K-word page: an address map only
				std::vector<std::pair<uint64_t, uint32_t>> v;
				for(const auto& kv : writePages[h]) v.push_back({kv.second, kv.first});
				std::sort(v.rbegin(), v.rend());
				o << (h ? "WRITE_PAGES handler" : "WRITE_PAGES main") << " pages " << v.size();
				for(size_t i = 0; i < v.size() && i < 24; ++i)
					o << " " << static_cast<char>(v[i].second >> 24) << ":" << hex6((v[i].second & 0xfff) << 12) << "=" << v[i].first;
				o << "\n";
			}
			o << "HTX_WRITE_SITES " << htxSites << " executed " << htxRuns << "\n";
			o << "PERIPH_ACCESS (main_r/main_w/handler_r/handler_w)";
			for(int bank = 0; bank < 2; ++bank)
				for(TWord i = 0; i < 0x1000; ++i)
				{
					const auto& c = periph[bank * 0x1000 + i];
					if(c[0] + c[1] + c[2] + c[3] == 0) continue;
					o << " " << (bank ? "y:" : "x:") << hex6(0xfff000 + i) << "=" << c[0] << "/" << c[1] << "/" << c[2] << "/" << c[3];
				}
			o << "\n";
			uint64_t rd[2] = {}, wr[2] = {}, distinctRead = 0, distinctWritten = 0, unwrittenMain = 0, unwrittenHandler = 0;
			std::vector<std::pair<TWord, TWord>> runs;
			for(TWord i = 0; i < 0x8000; ++i)
			{
				rd[0] += shared[i][0]; wr[0] += shared[i][1]; rd[1] += shared[i][2]; wr[1] += shared[i][3];
				if(shared[i][0] + shared[i][2]) ++distinctRead;
				if(sharedWritten[i]) ++distinctWritten;
				if(sharedReadUnwritten[i] & 1) ++unwrittenMain;
				if(sharedReadUnwritten[i] & 2) ++unwrittenHandler;
				if(!sharedReadUnwritten[i]) continue;
				const TWord a = 0x30000 + i;
				if(!runs.empty() && a - runs.back().second <= 16) runs.back().second = a; else runs.push_back({a, a});
			}
			for(int w = 0; w < 2; ++w)
			{
				std::vector<std::pair<uint64_t, uint32_t>> top;
				for(const auto& a : otherAccess) if(a.second[w]) top.emplace_back(a.second[w], a.first);
				std::sort(top.rbegin(), top.rend());
				o << (w ? "TOP_WRITES" : "TOP_READS") << " distinct " << top.size();
				for(size_t i = 0; i < top.size() && i < 12; ++i)
					o << " " << static_cast<char>(top[i].second >> 24) << ":" << hex6(top[i].second & 0xffffff) << "=" << top[i].first;
				o << "\n";
			}
			o << "ZERO_READS core0 " << zeroReads(otherAccess, 2) << "\n";
			o << "SHARED_ACCESS main_reads " << rd[0] << " main_writes " << wr[0] << " handler_reads " << rd[1]
			  << " handler_writes " << wr[1] << " distinct_read " << distinctRead << " distinct_written " << distinctWritten
			  << " read_before_core0_wrote main " << unwrittenMain << " handler " << unwrittenHandler << " ranges " << runs.size();
			for(size_t r = 0; r < runs.size() && r < 12; ++r) o << " " << hex6(runs[r].first) << "-" << hex6(runs[r].second);
			o << "\n";
		}
		if(c1) o << "ZERO_READS core1 " << zeroReads(reads1, 1) << "\n";
		if(c1)
		{
			o << "CORE0_PERIPH_WRITES";
			for(const auto& kv : c0Periph) o << " " << static_cast<char>(kv.first >> 24) << ":" << hex6(kv.first & 0xffffff) << "=" << kv.second;
			o << "\n";
			// shared-window reads by core 0, per 256-word block: total and the reading PCs (top 6)
			std::map<uint32_t, std::vector<std::pair<uint64_t, TWord>>> byBlock;
			for(const auto& kv : c0SharedReadPcs) byBlock[static_cast<uint32_t>(kv.first >> 16)].push_back({kv.second, static_cast<TWord>(kv.first & 0xffff)});
			o << "CORE0_VOICE_WORDS (word=reads/nonzero_reads@first_pc)";
			for(const auto& kv : c0VoiceWords)
				o << " " << static_cast<char>(kv.first >> 24) << ":" << hex6(kv.first & 0xffffff) << "=" << kv.second[0] << "/" << kv.second[1] << "@" << hex6(static_cast<TWord>(kv.second[2]));
			o << "\n";
			o << "CORE0_SHARED_READS (block=total pcs)";
			for(auto& b : byBlock)
			{
				uint64_t t = 0; for(const auto& e : b.second) t += e.second;
				std::sort(b.second.rbegin(), b.second.rend());
				o << " " << static_cast<char>(b.first >> 24) << ":" << hex6(((b.first & 0xffff) << 8) & 0xffffff) << "=" << t << "[";
				for(size_t i = 0; i < b.second.size() && i < 6; ++i) o << (i ? "," : "") << hex6(b.second[i].second);
				o << "]";
			}
			o << "\n";
		}
		if(c1 && splitUs >= 0)
		{
			auto pages = [&](const char* name, const std::map<uint32_t, uint64_t>& m, bool page)
			{
				o << name;
				for(const auto& kv : m) o << " " << static_cast<char>(kv.first >> 24) << ":" << hex6(page ? (kv.first & 0xffffff) << 12 : kv.first & 0xffffff) << "=" << kv.second;
				o << "\n";
			};
			pages("CORE1_WRITE_PAGES_BEFORE", c1WritePages[0], true);
			pages("CORE1_WRITE_PAGES_AFTER", c1WritePages[1], true);
			pages("CORE1_PERIPH_WRITES_BEFORE", c1Periph[0], false);
			pages("CORE1_PERIPH_WRITES_AFTER", c1Periph[1], false);
			for(int ph = 0; ph < 2; ++ph)
			{
				std::vector<std::pair<uint64_t, TWord>> v;
				uint64_t all = 0;
				for(const auto& kv : c1Pcs[ph]) { v.push_back({kv.second, kv.first}); all += kv.second; }
				std::sort(v.rbegin(), v.rend());
				o << (ph ? "CORE1_PCS_AFTER" : "CORE1_PCS_BEFORE") << " samples " << all << " distinct " << v.size() << " top";
				for(size_t i = 0; i < v.size() && i < 30; ++i) o << " " << hex6(v[i].second) << "=" << v[i].first;
				o << "\n";
				// PCs seen only in this phase
				if(ph)
				{
					o << "CORE1_PCS_ONLY_AFTER";
					size_t n = 0;
					for(const auto& kv : c1Pcs[1]) if(!c1Pcs[0].count(kv.first) && n++ < 80) o << " " << hex6(kv.first) << "=" << kv.second;
					o << "\n";
				}
			}
		}
		if(c1)
		{
			// core 1's reads of the shared window as runs of addresses with their total reads
			for(int ph = 0; ph < 2; ++ph)
			{
				o << (ph ? "CORE1_SHARED_WRITES_AFTER" : "CORE1_SHARED_WRITES_BEFORE");
				uint32_t rs = 0, pv = 0; uint64_t tot = 0; bool op = false;
				auto fl = [&]() { if(op) o << " " << static_cast<char>(rs >> 24) << ":" << hex6(rs & 0xffffff) << "-" << hex6(pv & 0xffffff) << "=" << tot; };
				for(const auto& kv : sharedWrites1[ph])
				{
					if(op && kv.first == pv + 1) { pv = kv.first; tot += kv.second; continue; }
					fl(); rs = pv = kv.first; tot = kv.second; op = true;
				}
				fl();
				o << "\n";
			}
			o << "CORE1_SHARED_READS";
			uint32_t runStart = 0, prev = 0; uint64_t total = 0; bool open = false;
			auto flush = [&]() { if(open) o << " " << static_cast<char>(runStart >> 24) << ":" << hex6(runStart & 0xffffff) << "-" << hex6(prev & 0xffffff) << "=" << total; };
			for(const auto& kv : sharedReads1)
			{
				if(open && kv.first == prev + 1) { prev = kv.first; total += kv.second; continue; }
				flush(); runStart = prev = kv.first; total = kv.second; open = true;
			}
			flush();
			o << "\n";
		}
		std::vector<std::pair<uint64_t, TWord>> hot;
		for(const auto& h : pcHist) hot.emplace_back(h.second, h.first);
		std::sort(hot.rbegin(), hot.rend());
		if(stalled) o << "STALL instruction_count_stopped_at_pc " << hex6(stallPc) << "\n";
		if(wav0.isOpen())
		{
			const TWord tcr = periphX.read(0xffffb5, Nop), tccr = periphX.read(0xffffb6, Nop);
			o << "WAV core0 frames " << wav0.frames() << " channels " << wav0.channels() << " frames_with_nonzero_sample " << txNonZero
			  << " tcr_te " << hex6(tcr & 0x3f) << " tcr_tmod " << ((tcr >> 8) & 3) << " tcr " << hex6(tcr) << " tcr_tsws " << hex6((tcr >> 10) & 0x1f)
			  << " tccr_tdc " << ((tccr >> 9) & 0x1f) << " frames_per_trace_second " << (wav0.frames() / std::max(1e-9, (traceNow() - tStart) / 1e6))
			  << " core1_wav_frames " << wav1.frames() << " core1_channels " << wav1.channels()
			  << " frames_with_nonzero_x0020_0027 " << txSourceNonZero;
			if(c1) o << " core1_tcr " << hex6(c1->periphX.read(0xffffb5, Nop)) << " core1_tccr " << hex6(c1->periphX.read(0xffffb6, Nop));
			o << "\n";
			wav0.close(); wav1.close();
		}
		{
			static const char* const iccNames[12] = {"ICPR2", "ICPR1", "ICAR4", "ICCR4", "ICDR4", "ICAR3", "ICCR3", "ICDR3", "ICCR2", "ICDR2", "ICCR1", "ICDR1"};
			for(int c = 0; c < (c1 ? 2 : 1); ++c)
			{
				o << "ICC core" << c << " (reads/writes)";
				for(int r = 0; r < 12; ++r)
					if(icc.reads[c][r] || icc.writes[c][r])
						o << " " << iccNames[r] << "=" << icc.reads[c][r] << "/" << icc.writes[c][r];
				if(icc.firstIcdr4Pc[c]) o << " first_icdr4_read pc " << hex6(icc.firstIcdr4Pc[c] & 0xffffff) << " instr " << icc.firstIcdr4Ic[c];
				o << "\n";
				o << "Y_PERIPH_WRITES core" << c << " (address=writes/nonzero/min/max)";
				for(const auto& kv : icc.yWrites[c])
					o << " " << hex6(kv.first) << "=" << kv.second.count << "/" << kv.second.nonzero << "/" << kv.second.lo << "/" << kv.second.hi;
				o << "\n";
				if(!icc.yTx[c].empty() && !wavPath.empty())
				{
					// the raw transmit-register writes, for a local look only: big-endian (address byte, 24-bit value)
					std::ofstream raw(wavPath + ".ytx" + std::to_string(c) + ".raw", std::ios::binary);
					for(const uint32_t w : icc.yTx[c]) { const char b[4] = {char(w >> 24), char(w >> 16), char(w >> 8), char(w)}; raw.write(b, 4); }
					o << "Y_TX core" << c << " words " << icc.yTx[c].size() << " file " << wavPath << ".ytx" << c << ".raw\n";
				}
			}
		}
		if(c1 && shareExt)
		{
			// external memory per 64K page: non-zero words in core 0's and core 1's view, and words that differ (counts only)
			o << "EXT_PAGES (page=core0_nonzero/core1_nonzero/differ)";
			for(TWord pg = OperandDecoder::ExtShared >> 16; pg < (memWords >> 16); ++pg)
			{
				uint64_t n0 = 0, n1 = 0, d = 0;
				for(TWord i = 0; i < 0x10000; ++i)
				{
					const TWord a = (pg << 16) | i, v0 = memory.get(MemArea_P, a), v1 = c1->memory.get(MemArea_P, a);
					n0 += v0 != 0; n1 += v1 != 0; d += v0 != v1;
				}
				if(n0 || n1 || d) o << " " << hex6(pg << 16).substr(0, 2) << "=" << n0 << "/" << n1 << "/" << d;
			}
			o << "\n";
		}
		if(c1)
		{
			o << "CORE1 instructions " << c1->dsp.getInstructionCounter() << " pc " << hex6(c1->dsp.getPC().toWord())
			  << " boot_words_fed " << next1 << "/" << feed1.size() << " shared_words_mirrored core0_to_core1 " << mirror0.words
			  << " core1_to_core0 " << mirror1.words << " htx_written " << (c1->periphX.getSHI().hasTxData() ? 1 : 0)
			  << " window_syncs " << windowSyncs << " window_words_copied " << windowWords << " ext_syncs " << extSyncs << " ext_words_copied " << extWords << " esai_tx_frames " << esaiTx1 << "\n";
			if(!pcHist1.empty())
			{
				std::vector<std::pair<uint64_t, TWord>> h1;
				uint64_t all = 0, top8 = 0;
				for(const auto& h : pcHist1) { h1.emplace_back(h.second, h.first); all += h.second; }
				std::sort(h1.rbegin(), h1.rend());
				for(size_t i = 0; i < h1.size() && i < 8; ++i) top8 += h1[i].first;
				o << "CORE1_HOT_SPREAD distinct " << h1.size() << " low " << hex6(pcHist1.begin()->first) << " high "
				  << hex6(pcHist1.rbegin()->first) << " top8_share " << (100.0 * top8 / all) << "%\n";
			}
			if(!disasmCore1Path.empty())
			{
				std::ofstream d(disasmCore1Path);
				Opcodes opcodes;
				Disassembler disasm(opcodes);
				for(TWord pc = 0; pc < 0x2000; )
				{
					std::string text;
					const auto len = disasm.disassemble(text, c1->memory.get(MemArea_P, pc), c1->memory.get(MemArea_P, pc + 1), 0, 0, pc);
					d << hex6(pc) << " " << text << "\n";
					pc += len ? len : 1;
				}
			}
		}
		if(!disasmEndPath.empty())
		{
			std::ofstream d(disasmEndPath);
			Opcodes opcodes;
			Disassembler disasm(opcodes);
			for(TWord pc = 0; pc < 0x8000; )
			{
				std::string text;
				const auto len = disasm.disassemble(text, memory.get(MemArea_P, pc), memory.get(MemArea_P, pc + 1), 0, 0, pc);
				d << hex6(pc) << " " << text << "\n";
				pc += len ? len : 1;
			}
		}
		o << "RUN instructions " << dsp.getInstructionCounter() << " steps " << steps << (useJit ? " jit" : " interpreter") << " pc " << hex6(dsp.getPC().toWord()) << " shi_enabled " << shi.isEnabled()
		  << " esai_rx " << esaiRx << " esai_tx " << esaiTx << " htx_words_out " << htxOut << "\n";

		// Interrupt vector table at VBA (slot addresses only): J = a JSR/JMP, N = another non-zero instruction.
		{
			Opcodes opcodes;
			Disassembler disasm(opcodes);
			const TWord vba = dsp.readRegs().vba.var & 0xffff00;
			std::string j, n;
			for(TWord slot = 0; slot < 0x100; slot += 2)
			{
				const TWord w0 = memory.get(MemArea_P, vba + slot), w1 = memory.get(MemArea_P, vba + slot + 1);
				if(!w0 && !w1) continue;
				std::string text;
				disasm.disassemble(text, w0, w1, 0, 0, vba + slot);
				const bool jump = text.rfind("jsr", 0) == 0 || text.rfind("jmp", 0) == 0 || text.rfind("bsr", 0) == 0 || text.rfind("bra", 0) == 0;
				std::ostringstream h; h << std::hex << slot;
				(jump ? j : n) += " " + h.str();
			}
			o << "VECTORS vba " << hex6(vba) << " jump_slots" << j << " other_slots" << n << "\n";
			o << "SHI_SLOTS";
			for(TWord v : {0x40u, 0x42u, 0x44u, 0x46u, 0x48u, 0x4Au, 0x4Cu})
			{
				const bool used = memory.get(MemArea_P, vba + v) || memory.get(MemArea_P, vba + v + 1);
				o << " " << std::hex << v << std::dec << (used ? "=used" : "=empty") << "/ipl" << int(dsp.getInterruptLevel(v));
			}
			o << "\n";
		}
		if(!hot.empty())
		{
			uint64_t top8 = 0, all = 0;
			for(size_t i = 0; i < hot.size(); ++i) { all += hot[i].first; if(i < 8) top8 += hot[i].first; }
			o << "HOT_SPREAD distinct " << hot.size() << " low " << hex6(pcHist.begin()->first) << " high "
			  << hex6(pcHist.rbegin()->first) << " top8_share " << (100.0 * top8 / all) << "%\n";
		}
		o << "HOT_PCS";
		for(size_t i = 0; i < hot.size() && i < 16; ++i) o << " " << hex6(hot[i].second) << "=" << hot[i].first;
		o << "\n";
	}
	catch(const std::exception& e)
	{
		std::cerr << "error: " << e.what() << "\n";
		return 1;
	}
	return 0;
}
