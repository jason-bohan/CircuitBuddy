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
// The program words are Novation's: keep inputs and the report's PC lists on that computer.
#include <algorithm>
#include <array>
#include <cstdint>
#include <fstream>
#include <iostream>
#include <iterator>
#include <map>
#include <regex>
#include <sstream>
#include <stdexcept>
#include <string>
#include <vector>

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

	std::vector<double> readTimes(const std::string& path)
	{
		std::ifstream f(path);
		std::vector<double> out;
		std::string line;
		while(std::getline(f, line))
			if(!line.empty() && line[0] != '#') out.push_back(std::stod(line));
		return out;
	}

	std::string hex6(TWord v) { std::ostringstream s; s << std::hex; s.width(6); s.fill('0'); s << (v & 0xffffff); return s.str(); }
}

int main(int argc, char** argv)
{
	std::string bootPath, framesPath, outPath, timesPath;
	bool romBoot = false, useJit = false;
	double mips = 245.76;           // 163,840 cycles per 32-frame block at 48,046.875 Hz (Arrhythmia's budget)
	double runUs = 200000;          // without frames: how long to run after boot
	for(int i = 1; i < argc; ++i)
	{
		const std::string a = argv[i];
		auto next = [&]() -> std::string { if(++i >= argc) throw std::runtime_error(a + " needs a value"); return argv[i]; };
		if(a == "--boot") bootPath = next();
		else if(a == "--frames") framesPath = next();
		else if(a == "--out") outPath = next();
		else if(a == "--mips") mips = std::stod(next());
		else if(a == "--run-us") runUs = std::stod(next());
		else if(a == "--boot-times") timesPath = next();
		else if(a == "--rom-boot") romBoot = true;
		else if(a == "--jit") useJit = true;
		else { std::cerr << "usage: rhythm_dsp --boot FILE [--boot-times FILE] [--rom-boot] [--jit] [--frames FILE] [--mips N] [--run-us N] [--out FILE]\n"; return 2; }
	}
	if(bootPath.empty()) { std::cerr << "--boot is required\n"; return 2; }

	try
	{
		const auto stream = readU24(bootPath);
		const auto blocks = parseBoot(stream);
		if(timesPath.empty() && bootPath.size() > 4 && bootPath.compare(bootPath.size() - 4, 4, ".u24") == 0)
			timesPath = bootPath.substr(0, bootPath.size() - 4) + "-times.txt";
		std::vector<double> times;
		if(!timesPath.empty() && std::ifstream(timesPath)) times = readTimes(timesPath);
		if(!times.empty() && times.size() != stream.size()) throw std::runtime_error(timesPath + ": one time per boot word expected");
		if(romBoot && times.empty()) throw std::runtime_error("--rom-boot needs the boot word times (--boot-times)");

		// P, X and Y share their words from the shared RAM up (0x030000), as on the DSP56724.
		DefaultMemoryValidator validator;
		Memory memory(validator, 0x400000, 0x400000, 0x030000);
		Peripherals56362 periphX;
		PeripheralsNop periphY;
		DSP dsp(memory, &periphX, &periphY);
		// No host audio thread here: the ESAI's default ring buffers would block the core on its first RX read
		// (nobody feeds input) or once 'full' of TX output. Feed silence and count what the core sends instead.
		uint64_t esaiRx = 0, esaiTx = 0;
		periphX.getEsai().setReadRxCallback([&](uint64_t& i, Audio::RxFrame& v) { v = {}; ++i; ++esaiRx; });
		periphX.getEsai().setWriteTxCallback([&](uint64_t& i, const Audio::TxFrame&) { ++i; ++esaiTx; });

		// --rom-boot: the ROM has stored the loader (the first block) and jumps to it after its last word.
		// Otherwise every block goes straight to its address and the core starts at the last one.
		const size_t loaded = romBoot ? 1 : blocks.size();
		for(size_t bi = 0; bi < loaded; ++bi)
			for(TWord k = 0; k < blocks[bi].count; ++k)
				dsp.memWriteP(blocks[bi].address + k, blocks[bi].words[k]);   // through the DSP, so the JIT drops code it compiled for the zeroed memory
		const TWord entry = romBoot ? blocks.front().address : blocks.back().address;
		dsp.setPC(entry);
		const size_t loaderEnd = 2 + blocks.front().count;     // stream index after the loader's last word
		// Trace time at which the core starts: after the last word it was sent (or the ROM had), else the first frame.
		double tStart = times.empty() ? -1 : (romBoot ? times[loaderEnd - 1] : times.back());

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
		struct Feed { double us; TWord word; bool command; bool frame; };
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
		if(tStart < 0) tStart = frames.empty() ? 0 : frames.front().us;   // no boot times: frames start at once

		bool inRom = false;   // --rom-boot: the program jumped into the boot ROM ($FFxxxx), which the harness stands in for
		size_t next = 0;
		uint64_t unread = 0, sent = 0, framesUnread = 0;
		std::map<std::string, std::map<std::string, int>> replies;   // read command -> reply word -> count
		int pendingRead = -1;
		auto deliver = [&](const Feed& f)
		{
			if(!f.frame)
			{
				if((shi.read(SHI::HCSR) >> SHI::HCSR_HRNE) & 1) ++unread;   // the previous word is still waiting
				shi.exchange(f.word);
				return;
			}
			if((shi.read(SHI::HCSR) >> SHI::HCSR_HRNE) & 1) ++framesUnread;   // the core has not read the previous one
			const TWord back = shi.exchange(f.word);
			++sent;
			if(pendingRead >= 0 && !f.command && f.word == 0x400000)
			{
				++replies[hex6(static_cast<TWord>(pendingRead))][hex6(back)];
				pendingRead = -1;
			}
			else
				pendingRead = (f.command && (f.word & 0x800000)) ? static_cast<int>(f.word) : -1;
		};
		periphX.setExecCallback([&]() -> uint32_t
		{
			if(inRom) return 64;
			const double now = static_cast<double>(dsp.getInstructionCounter());
			while(next < feed.size())
			{
				const double due = (feed[next].us - tStart) * mips;
				if(due > now) return static_cast<uint32_t>(std::min(4096.0, std::max(1.0, due - now)));
				deliver(feed[next++]);
			}
			return 4096;
		});

		// Run until trace time us. watchLo/Hi: note the first PC outside that range (seen between steps).
		TWord watchLo = 1, watchHi = 0; int64_t leftTo = -1;
		bool stalled = false; TWord stallPc = 0;   // a million steps without the instruction count moving
		std::string romLoads;
		auto runUntil = [&](double us)
		{
			uint64_t still = 0, last = dsp.getInstructionCounter();
			while(!stalled)
			{
				const auto target = static_cast<uint64_t>(std::max(0.0, us - tStart) * mips);
				const auto now = dsp.getInstructionCounter();
				if(now >= target) break;
				if(now == last) { if(++still > 1000000) { stalled = true; stallPc = dsp.getPC().toWord(); break; } }
				else { still = 0; last = now; }

				// One instruction at a time on the interpreter by default. A lone JIT exec() leaves PC at a block's
				// start when the block ends without a branch (a peripheral write, for one), so a boot loader repeats
				// its first instruction forever; --jit keeps the old, faster path for comparison.
				if(useJit) dsp.exec(); else dsp.execInterpreter();
				++steps;
				const TWord pc = dsp.getPC().toWord();
				if(romBoot && pc >= 0xff0000)
				{
					// Back in the boot ROM: it reads the next block from the SHI (count, address, words) into P
					// memory and jumps to its address, as it did for the first block.
					if(next + 2 > streamItems || next + 2 + feed[next].word > streamItems) { inRom = true; break; }
					const TWord count = feed[next].word, address = feed[next + 1].word;
					for(TWord n = 0; n < count; ++n) dsp.memWriteP(address + n, feed[next + 2 + n].word);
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
				m[a].resize(0x30000);
				for(TWord i = 0; i < 0x30000; ++i) m[a][i] = memory.get(static_cast<EMemArea>(a), i);
			}
			return m;
		};

		// changed addresses per memory, as ranges (runs closer than 16 words merged); addresses only
		auto printChanges = [&](const char* tag, const auto& before, const auto& after)
		{
			for(int a = 0; a < 3; ++a)
			{
				std::vector<std::pair<TWord, TWord>> runs; uint64_t changed = 0;
				for(TWord i = 0; i < 0x30000; ++i)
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
			runUntil(tEnd + runUs);
		else
		{
			o << "SETTLE first_frame_after_start_us " << (frames.front().us - tStart) << "\n";
			runUntil(frames.front().us - 1);
			const auto beforeFrames = snapshot();
			runUntil(frames.back().us + 100);
			printChanges("FRAMES_CHANGED", beforeFrames, snapshot());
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
		std::vector<std::pair<uint64_t, TWord>> hot;
		for(const auto& h : pcHist) hot.emplace_back(h.second, h.first);
		std::sort(hot.rbegin(), hot.rend());
		if(stalled) o << "STALL instruction_count_stopped_at_pc " << hex6(stallPc) << "\n";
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
