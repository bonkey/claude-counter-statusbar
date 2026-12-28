# Claude Counter

A statusline for [Claude Code](https://claude.ai/code) showing token usage, cost, and real rate limit utilization.

![Claude Counter statusline demo](docs/statusbar-demo.png)

## Features

- **Powerline ribbon** — Segments joined into one band, on by default: the directory and session name in cyan and pink, then a background that steps from light under the model to dark under the last segment. Dark and light palettes (`--powerline-theme`). Needs a Nerd Font or a terminal that draws powerline glyphs, see [Terminal rendering](#terminal-rendering); `--no-powerline` separates segments with a character instead
- **Current directory + model + reasoning effort** — At-a-glance context (read from `~/.claude/settings.json`, configurable icon presets)
- **Session name** — Shown next to the directory when the session has a name (`/rename`, `--name`) or an AI-generated title
- **Git branch** — On by default, shown only when the line does not already imply it (`--no-git` to disable):
  - Main checkout: always, dimmed
  - Linked worktree whose folder ends with the branch (`<repo>.<branch>`, `/` as `-`, as worktrunk names it): only while the session has no name
  - Linked worktree on another branch: in orange
  - Detached HEAD: the short commit hash, in orange
  - Linked worktree, with [worktrunk](https://worktrunk.dev) installed: its status symbols from `wt list statusline` after the branch, or after the badges when the branch is hidden (`!?↑` for modified and untracked files, ahead of the default branch; see [Status symbols](https://worktrunk.dev/list/#status-symbols))
- **Token progress bar** — Context usage with color-coded warnings (blue → yellow → red)
- **Colored percentages** — Shaded green → orange → red as usage grows (`--no-pct-color` to disable)
- **Estimated API cost** — What this session would cost on the Anthropic API, as Claude Code estimates it, shown as `💰0.10`
- **Water, energy and CO₂e footprint** — Estimated water your tokens consume (data-center cooling + electricity generation), the electricity behind it, and the grid's CO₂e emissions, for the session (`💧494mL 🔌142Wh 🏭50g`) and the billing period (`💧1.3kL/mo 🔌374kWh/mo 🏭131kg/mo`). `--icons=nerd` or `--icons=nerd-color` shows Nerd Font glyphs instead of emoji
- **Session usage bar (5h)** — Rolling 5-hour rate limit utilization with reset countdown + accumulated API cost. Hidden on Ultra accounts, which have no 5-hour limit, or shown as `5h ∞` with `--no-hide-absent-5h`
- **Weekly usage bar (7d)** — Rolling 7-day rate limit utilization with reset countdown + accumulated API cost
- **Billing period total** — Accumulated cost for the current billing cycle (resets on configurable billing day)
- **6 bar styles** — `dots` (default), `text`, `bar`, `ball`, `capped`, `filled`, or `off` for no bars
- **Style-matched separators** — With `--no-powerline`, the separator character matches the bar style (overridable)
- **Bold labels** — `ctx`, `5h` and `7d` stand out from the colored bars and percentages

## Installation

Install the tool once with `uv`:

```bash
uv tool install git+https://github.com/bonkey/claude-counter-statusbar
```

Or with `pipx`:

```bash
pipx install git+https://github.com/bonkey/claude-counter-statusbar
```

Or with `mise`, which installs from GitHub releases:

```toml
[tools]
"pipx:bonkey/claude-counter-statusbar" = "latest"
```

Then add to `~/.claude/settings.json`:

```json
{
  "statusLine": {
    "type": "command",
    "command": "claude-counter"
  }
}
```

If Claude Code cannot find `claude-counter`, use its full path. `uv tool dir --bin` prints the directory, usually `~/.local/bin`.

To update, run `uv tool upgrade claude-counter`, `pipx upgrade claude-counter` or `mise upgrade`.

Do not put `uvx --from git+…` in the status line command. uv then fetches the repository from GitHub on every status line refresh, in every open session.

### Options

| Flag | Default | Description |
|------|---------|-------------|
| `--style` | `dots` | Bar style: `text`, `bar`, `ball`, `capped`, `dots`, `filled`, `off` |
| `--powerline` / `--no-powerline` | on | Join segments as a powerline ribbon. Needs a Nerd Font or a terminal that draws U+E0B0, see [Terminal rendering](#terminal-rendering). `--no-powerline` separates segments with `--separator` |
| `--powerline-theme` | `auto` | Ribbon palette: `dark`, `light`, or `auto`, which follows Claude Code's `theme` setting when it names a light or dark theme and uses `dark` otherwise |
| `--separator` | *(matches style)* | Separator character between segments with `--no-powerline` |
| `--git` / `--no-git` | on | Show current git branch |
| `--no-usage` | off | Disable rate limit usage bars |
| `--no-5h` | off | Disable the 5-hour session limit segment |
| `--hide-absent-5h` / `--no-hide-absent-5h` | on | Hide the 5-hour segment when Claude Code reports no 5-hour window and none reset in the last 5 hours, as for Ultra accounts. `--no-hide-absent-5h` shows `5h ∞` instead |
| `--no-7d` | off | Disable the 7-day weekly limit segment |
| `--percent` / `--no-percent` | on | Show usage percentages |
| `--pct-color` / `--no-pct-color` | on | Color percentages green (≤50%) → orange (≤80%) → red |
| `--no-cost` | off | Disable estimated API cost display |
| `--no-total` | off | Disable billing period total cost display |
| `--no-water` | off | Disable estimated water footprint display |
| `--no-energy` | off | Disable estimated energy display |
| `--no-co2` | off | Disable estimated CO₂e emissions display |
| `--icons` | `emoji` | Icons for cost, water, energy and CO₂e: `emoji` (`💰💧🔌🏭`), `nerd` (Nerd Font glyphs `nf-fa-dollar`, `nf-fa-tint`, `nf-fa-plug`, `nf-md-molecule_co2`, in the text color), or `nerd-color` (the same glyphs in green, blue, yellow and the bright text color) |
| `--billing-day` | `1` | Day of month billing resets |
| `--effort-icons` | `arrows` | Effort preset (`arrows`, `circles`, `bubbles`, `style`) or custom icons comma-separated (one per tier, low→ultracode) |
| `--sync` | off | Scan historical transcripts to backfill cost data, then exit |

Example with all options:

```json
{
  "statusLine": {
    "type": "command",
    "command": "claude-counter --style=dots"
  }
}
```

### Bar styles

| Style | Bar | Separator (`--no-powerline`) |
|-------|-----|------------------------------|
| `dots` (default) | `●●●○○` | `●` |
| `bar` | `██░░░` | `█` |
| `ball` | `──●──` | `●` |
| `capped` | `━━╸┄┄` | `━` |
| `filled` | `■■□□□` | `■` |
| `text` | `~19.0k 40%` | `●` |
| `off` | `40%` (no bar) | `●` |

### Effort icon presets

Mirrors Claude Code's effort ramp `low · medium · high · xhigh · max`, plus
`ultracode` (shown in magenta) as the top state. `fastMode` is layered on top as
an orange ⚡ suffix when enabled.

| Preset | Low | Medium | High | xHigh | Max | Ultracode |
|--------|-----|--------|------|-------|-----|-----------|
| `arrows` (default) | ↓ | → | ↑ | ⇈ | ⇑ | ✦ |
| `circles` | ○ | ◐ | ● | ◉ | ◈ | ✦ |
| `bubbles` | 🫧 | 💭 | 🧠 | 🔥 | 🌋 | ✨ |
| `style` | `●○○○○○` | `●●○○○○` | … | … | … | `●●●●●●` (matches `--style`) |

Colors ramp green → red across the tiers, with ultracode in magenta.

Custom: `--effort-icons='○,◐,●,◉,◈,✦'` — one icon per tier (low→ultracode).
Fewer icons clamp to the last, so a future tier never renders blank.

### Alternative: install globally

```bash
pip install git+https://github.com/bonkey/claude-counter-statusbar
```

Then use `"command": "claude-counter"` (with any flags).

## How it works

Claude Code sends JSON via stdin after each assistant message. The script reads `context_window`, `cost`, `model`, `workspace`, `rate_limits`, `session_id`, and `transcript_path` fields and renders a compact status line with ANSI colors. Reasoning effort is resolved like Claude Code's own logic: `ultracode` (from `~/.claude/settings.json`) wins, then the active per-turn effort (the `CLAUDE_EFFORT` env var, which reflects session overrides and can reach `max`), then the persisted `effortLevel` default in settings. `fastMode` from settings is shown as a ⚡ suffix.

Run `claude-counter --sync` to backfill historical costs from Claude Code transcripts (`~/.claude/projects/*/*.jsonl` and their subagent transcripts). It also fetches the latest model pricing from [LiteLLM](https://github.com/BerriAI/litellm). Scans all sessions in the current billing period (deduplicated by request ID) and populates the cost state, including the accumulated water footprint. The status line runs the same scan in the background, with the cached pricing, when it sees a session with no stored cost, such as a new one, at most once every 5 minutes. Each status line update records the current session's cost and water.

The session cost is `cost.total_cost_usd` from Claude Code, its own estimate at list price. Each session's latest cost is stored in `~/.claude/.claude-counter-cost-state.json`, and their sum is the billing period total (`/mo`). `--sync` takes each session's total from the `cost-state` entry Claude Code writes into the transcript when a session ends. It is the same figure the status line shows, and it includes calls the transcript leaves out, such as away summaries and compaction. A session that Claude Code moves into a background session is counted once, in the continuation, whose total includes it: the status line drops the original's stored total when it refreshes the continuation, and `--sync` drops it once the continuation has a total. Sessions without a `cost-state` entry (older Claude Code versions, or sessions that have not ended) are priced per request at LiteLLM's rates for the model: input, output, cache reads, and 5-minute or 1-hour cache writes, plus any advisor calls at the advisor's model. That misses the calls the transcript leaves out, so those sessions come out below Claude Code's figure until the status line records it. A scan keeps a larger cost the status line stored for such a session, or for a resumed session whose transcript has requests after its last `cost-state` entry, and keeps this period's sessions whose transcripts it cannot find, such as ones Claude Code has deleted.

### Water, energy and CO₂e footprint

The `💧` segments estimate how many liters of water your token usage consumes: for the session, from its transcript and its subagents' transcripts on each update (`💧7.7L`), and accumulated per billing period (`💧1.4kL/mo`). The `🔌` and `🏭` segments beside them show the energy the estimate rests on and the CO₂e the grid emits generating it. The calculation has two steps: tokens → energy, then energy → water and CO₂e.

**Step 1 — tokens → energy.** The energy rates are anchored on the only published *measured* Claude figure: ["How Hungry is AI?" (2025)](https://arxiv.org/html/2505.09598v1) benchmarked Claude Sonnet at ~5.5 Wh for a 10k-input/1.5k-output query. Splitting that between prefill and decode (a decoded token costs roughly 10× a prefilled one — generation is sequential, prompt reading is parallel) gives:

| Token type | Energy | Why |
|------------|--------|-----|
| Input (plain or cache write) | 0.22 Wh / 1k | prefill compute |
| Cache read | 0.022 Wh / 1k | skips prefill — 10% of plain input |
| Output | 2.2 Wh / 1k | sequential decode, ~10× prefill per token |

Those are Sonnet-class rates. Each model is scaled by its API input price relative to the measured Sonnet's $3/MTok, as a rough proxy for model compute: Haiku 5.5 1/30×, Sonnet 5.5 ⅔×, Opus 5.5 1.33×, Fable 5.2 2.67×.

**Step 2 — energy → water.** Data centers consume water in two places, added up per the standard academic model ([Li et al. 2023](https://arxiv.org/pdf/2304.03271)), which [OpenAI's inference study](https://cdn.openai.com/pdf/inference-energy-and-water-use.pdf) also uses:

```
water = energy × (WUE_onsite / PUE + WUE_offsite)
      = energy × (0.39 / 1.16  +  3.14)  ≈  energy × 3.5 L/kWh
```

- `energy` is measured at the facility meter, so it includes cooling and other overhead.
- `WUE_onsite` = 0.39 L/kWh — water evaporated by the data center's own cooling, per kWh of *IT* (server) energy. Dividing by `PUE` = 1.16 (power usage effectiveness, facility energy ÷ IT energy) makes it per kWh of facility energy. OpenAI's study implies both for its July 2026 fleet: a mean query used 2.9 Wh, 2.5 Wh of it IT energy, and 0.97 mL of onsite water.
- `WUE_offsite` = 3.14 L/kWh — water evaporated generating the electricity itself (hydro reservoirs, thermal plant cooling; Li et al.'s US grid average). This term dominates ~9:1.

OpenAI estimated power-plant water for its US sites only, so its figures give no exact `WUE_offsite`. Its mean query's 11 mL of grid water, or 5.7 mL when hydropower counts no water, over 2.9 Wh implies 2.0–3.8 L/kWh. The 3.14 sits inside that band.

**Step 3 — energy → CO₂e.** The grid emits 0.35 kg CO₂e per kWh: the US average, location-based, from [EPA eGRID2023](https://www.epa.gov/egrid/summary-data) (770.9 lb/MWh). Clean-energy purchases are not subtracted; OpenAI found that counting them lowers its Google sites' emissions by 89%.

**Worked example** — a Fable 5.2 session with 10k plain input, 20k cache-write, 120k cache-read, and 20k output tokens:

```
energy = 2.67 × (10 × 0.22  +  20 × 0.22  +  120 × 0.022  +  20 × 2.2)   [Fable scale × Wh]
       = 2.67 × (2.2 + 4.4 + 2.64 + 44) = 2.67 × 53.2 Wh ≈ 142 Wh   →   🔌142Wh
water  = 0.142 kWh × 3.48 L/kWh ≈ 0.49 L                              →   💧494mL
CO₂e   = 0.142 kWh × 0.35 kg/kWh ≈ 50 g                               →   🏭50g
```

Note that output tokens dominate the footprint even though input tokens dominate the count. A cache read, the bulk of a Claude Code session's tokens, costs a tenth of an input token. OpenAI counts no energy for cached tokens, but it divides each server's whole energy among the uncached and generated tokens, so their rate already includes the cost of a cached context. The Sonnet anchor here is a short, uncached query, so the cache-read term is what grows with a long cached context. In typical sessions it makes up about a third of the energy.

Treat it as an order-of-magnitude estimate: published figures span ~1000× depending on scope. [Google reports 0.26 mL per median Gemini prompt](https://cloud.google.com/blog/products/infrastructure/measuring-the-environmental-impact-of-ai-inference), counting onsite cooling only. [OpenAI's study](https://openai.com/index/how-much-water-and-electricity-does-ai-use/) reports a median ChatGPT or Codex query at 0.33 Wh, 0.002 mL of onsite water and 0.91 mL of power-plant water, and a mean query at 2.9 Wh, 0.97 mL and 11 mL; a few long agentic tasks pull the mean up. [Mistral's full lifecycle analysis](https://mistral.ai/news/our-contribution-to-a-global-environmental-standard-for-ai/) reports 45 mL per 400-token response, including amortized training and hardware. This estimate counts cooling and electricity generation, but not hardware manufacturing or training. Disable the figures with `--no-water`, `--no-energy` and `--no-co2`.

**In everyday terms** — each column stands alone: by the factors above, 10 kWh goes with about 35 L and 3.5 kg, not 10 of each.

| | Water (L) | Energy (kWh) | CO₂e (kg) |
|---|-----------|--------------|-----------|
| **10** | 2 toilet flushes | a fridge for 6 days, or a US home for 8 hours | 41 km in a gasoline car, or 85 km on a long-haul flight |
| **100** | 2 laundry loads | a fridge for 2 months, or a US home for 3 days | 410 km by car, or 850 km by air |
| **1000** | 16 showers, or one American's home use for 3 days | a fridge for 1.6 years, or a US home for 5 weeks | 4,100 km by car, or 8,500 km by air |

Per item: [4.8 L a flush](https://www.epa.gov/watersense/residential-toilets), [53 L a load](https://www.energystar.gov/products/clothes_washers) (efficient models), [64 L a shower](https://www.epa.gov/sites/default/files/2017-02/documents/ws-ourwater-shower-better-learning-resource_0.pdf) and [310 L a day per American](https://www.epa.gov/watersense/statistics-and-facts); [618 kWh a year for a fridge](https://www.eia.gov/consumption/residential/data/2020/c&e/pdf/ce5.3b.pdf) and [10,791 kWh for a US home](https://www.eia.gov/tools/faqs/faq.php?id=97&t=3); [0.244 kg/km for a car](https://www.epa.gov/energy/greenhouse-gas-equivalencies-calculator-calculations-and-references) and [0.117 kg/km per economy passenger](https://www.gov.uk/government/publications/greenhouse-gas-reporting-conversion-factors-2026), including aviation's non-CO₂ warming. The household figures count water from the tap, the `💧` figure water evaporated.

### Pricing

Model pricing (input, output, cache read, 5-minute and 1-hour cache write) is fetched automatically from [LiteLLM](https://github.com/BerriAI/litellm) and cached in `~/.claude/.claude-counter-pricing-cache.json` (refreshed every 24 hours). The refresh runs in a **detached background process** — the status line itself never makes a blocking network call, so a slow or failing network can't stall or garble rendering. (Attempts are throttled to once per hour and tracked in `~/.claude/.claude-counter-pricing-refresh`.)

The context percentage is Claude Code's own `used_percentage`. Since Claude Code 2.1.336 it counts against the auto-compact window, like `/context`, so a 1M model that auto-compacts at 400k shows `19%/400k(1M)`, with the model's full window in parentheses when it differs. Claude Code does not send that window's size, so the status line works it out from the token count and the rounded percentage: at a few percent an unusual window can show as a rounder size. Both sizes are hidden at 0% and 100%, where the window cannot be worked out.

Rate limit utilization (session 5h and weekly 7d) is read from the native `rate_limits` field provided by Claude Code ≥2.1.80. If the field is absent (older versions), usage bars are simply not shown. Claude Code drops a window from `rate_limits` once its reset time passes, and reports it again with the next API response, which starts a new window. The status line stores each window's reset time in `~/.claude/.claude-counter-cost-state.json`, so a missing window that reset less than one window length ago (5 hours or 7 days) shows `0%` with no countdown. A window that was not reported in that time is hidden. Ultra accounts have no 5-hour limit, so their 5h segment is hidden, or shows `5h ∞` with `--no-hide-absent-5h`. After a switch to an account without a window, the previous account's reset can show `0%` for up to one window length.

### Terminal rendering

The status line is built to be safe for Claude Code's TUI renderer: it emits a **single line** of plain text plus SGR colour codes only — no cursor-movement, screen-clear, OSC, or other escape sequences. Externally-sourced text (git branch, directory, session name, model name) is stripped of control characters before display, and the whole line is truncated to the terminal width Claude Code reports via `COLUMNS` (with an `…` ellipsis) so it never wraps onto a second row. The default `arrows` effort preset and the geometric bar glyphs are width-safe; the `bubbles` preset, the `⚡` fastMode suffix, and the `💰` cost, `💧` water, `🔌` energy and `🏭` CO₂e indicators use full-width emoji, whose rendered width some terminals measure differently. `--icons=nerd` and `--icons=nerd-color` replace the four indicators with one-column Nerd Font glyphs, each followed by a space, which need a Nerd Font.

The default powerline ribbon draws its arrows with the Private Use Area glyphs U+E0B0 and U+E0B1 (one column each). They need a [Nerd Font](https://www.nerdfonts.com/) or a powerline-patched font, or a terminal that draws them itself, such as Ghostty. Other fonts show missing-glyph boxes instead; `--no-powerline` uses plain separator characters. The ribbon sets its own background and text colors, so pick the palette that suits the terminal with `--powerline-theme`. The script runs without access to the terminal and cannot ask it for its background color.

> If you still see garbled/duplicated status lines, it's most likely a Claude Code renderer issue rather than this script — try updating Claude Code, setting `CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC=1`, or `/clear`.

## Credits

- Original browser extension by [shellac](https://github.com/she-llac)
- Bar styles and separator concept from [claude-powerline](https://github.com/Owloops/claude-powerline) by Owloops
- Rewritten as Claude Code statusline by [Claude](https://claude.ai) (Anthropic)
- Inspired by [Claude Usage Tracker](https://github.com/lugia19/Claude-Usage-Extension) by lugia19

## License

MIT
