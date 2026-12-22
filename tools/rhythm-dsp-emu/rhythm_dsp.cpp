// SPDX-License-Identifier: GPL-3.0-only
// Runs the Circuit Rhythm's own sound program on the dsp56300 interpreter (GPL v3), one core at a time.
// docs/RHYTHM_DSP_LINK.md, roadmap step 5. Inputs come from `dsp_trace.py extract` on the owner's computer:
//   --boot FILE    the bootstrap stream the main chip sent to this core (count, address, words; several blocks)
//   --frames FILE  optional: the word-mode frames after boot, one per line "<us> <c|d> <hex word>"
// The program words are Novation's: keep inputs and the report's PC lists on that computer.
#include <algorithm>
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

	std::string hex6(TWord v) { std::ostringstream s; s << std::hex; s.width(6); s.fill('0'); s << (v & 0xffffff); return s.str(); }
}

int main(int argc, char** argv)
{
	std::string bootPath, framesPath, outPath;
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
		else { std::cerr << "usage: rhythm_dsp --boot FILE [--frames FILE] [--mips N] [--run-us N] [--out FILE]\n"; return 2; }
	}
	if(bootPath.empty()) { std::cerr << "--boot is required\n"; return 2; }

	try
	{
		const auto blocks = parseBoot(readU24(bootPath));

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

		for(const auto& b : blocks)
			for(TWord k = 0; k < b.count; ++k)
				memory.set(MemArea_P, b.address + k, b.words[k]);
		const TWord entry = blocks.back().address;
		dsp.setPC(entry);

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
			for(const auto& b : blocks)
				for(TWord k = 0; k < b.count; ++k)
				{
					const TWord pc = b.address + k;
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
		uint64_t instructions = 0;
		auto runUntil = [&](double us)
		{
			const auto target = static_cast<uint64_t>(us * mips);
			while(instructions < target)
			{
				dsp.exec();
				++instructions;
				if((instructions & 0x3f) == 0) ++pcHist[dsp.getPC().toWord()];
			}
		};

		auto& shi = periphX.getSHI();
		if(framesPath.empty())
		{
			runUntil(runUs);
		}
		else
		{
			const auto frames = readFrames(framesPath);
			const double t0 = frames.empty() ? 0 : frames.front().us;
			std::map<std::string, std::map<std::string, int>> replies;   // read command -> reply word -> count
			int pendingRead = -1;
			uint64_t sent = 0;
			for(const auto& f : frames)
			{
				runUntil(f.us - t0);
				const TWord back = shi.exchange(f.word);
				++sent;
				if(pendingRead >= 0 && !f.command && f.word == 0x400000)
				{
					++replies[hex6(static_cast<TWord>(pendingRead))][hex6(back)];
					pendingRead = -1;
				}
				else
					pendingRead = (f.command && (f.word & 0x800000)) ? static_cast<int>(f.word) : -1;
			}
			o << "FRAMES sent " << sent << " shi_enabled " << shi.isEnabled() << "\n";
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
		o << "RUN instructions " << instructions << " pc " << hex6(dsp.getPC().toWord()) << " shi_enabled " << shi.isEnabled()
		  << " esai_rx " << esaiRx << " esai_tx " << esaiTx << "\n";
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
