import io
import json
import os
import re
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from datetime import datetime, timezone
from unittest import mock

from claude_counter import statusline as sl

SID = "11111111-2222-3333-4444-555555555555"


class IsolatedTestCase(unittest.TestCase):
    """Points every file the script reads or writes into a temporary folder."""

    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.dir = tmp.name
        self.transcripts = os.path.join(self.dir, "projects")
        os.makedirs(self.transcripts)
        for name, value in {
            "COST_STATE_FILE": os.path.join(self.dir, "state.json"),
            "PRICING_CACHE_FILE": os.path.join(self.dir, "pricing.json"),
            "PRICING_REFRESH_STAMP_FILE": os.path.join(self.dir, "refresh"),
            "SYNC_STAMP_FILE": os.path.join(self.dir, "sync"),
            "CLAUDE_SETTINGS_FILE": os.path.join(self.dir, "settings.json"),
            "TRANSCRIPT_DIR": self.transcripts,
            "API_PRICING": dict(sl.FALLBACK_PRICING),
            "BILLING_DAY": sl.BILLING_DAY,  # --billing-day sets it
        }.items():
            patcher = mock.patch.object(sl, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        popen = mock.patch.object(sl.subprocess, "Popen")
        popen.start()
        self.addCleanup(popen.stop)
        env = mock.patch.dict(os.environ, {"COLUMNS": "1000"})
        env.start()
        self.addCleanup(env.stop)

    def write_state(self, **fields):
        state = {"billing_period": sl._billing_period_key(), **fields}
        with open(sl.COST_STATE_FILE, "w") as f:
            json.dump(state, f)

    def read_state(self):
        with open(sl.COST_STATE_FILE) as f:
            return json.load(f)

    def write_transcript(self, path, entries):
        path = os.path.join(self.transcripts, path)
        os.makedirs(os.path.dirname(path), exist_ok=True)
        with open(path, "w") as f:
            f.writelines(json.dumps(e) + "\n" for e in entries)

    def render(self, payload, *args):
        argv = ["claude-counter", "--no-git", "--no-powerline", *args]
        out = io.StringIO()
        with mock.patch.object(sys, "argv", argv), \
                mock.patch.object(sys, "stdin", io.StringIO(json.dumps(payload))), \
                redirect_stdout(out):
            sl.main()
        return out.getvalue()


def payload(**extra):
    data = {
        "session_id": SID,
        "cwd": "/tmp/app",
        "model": {"display_name": "Opus 5.5"},
        "context_window": {
            "total_input_tokens": 300_000,
            "total_output_tokens": 500,
            "context_window_size": 1_000_000,
            "used_percentage": 30,
            "current_usage": {"cache_read_input_tokens": 299_000, "cache_creation_input_tokens": 900},
        },
    }
    data.update(extra)
    return data


class LiveRenderTests(IsolatedTestCase):
    def test_session_cost_is_claude_codes_total_cost(self):
        self.write_state()
        out = self.render(payload(cost={"total_cost_usd": 12.34}))
        self.assertIn(f"{sl.COST_ICON}12.34", out)
        self.assertEqual(self.read_state()["billing_sessions"], {SID: 12.34})

    def render_context(self, tokens, pct, size=1_000_000):
        out = self.render(payload(context_window={
            "total_input_tokens": tokens, "context_window_size": size, "used_percentage": pct,
        }), "--style=off", "--no-pct-color")
        return re.sub(r"\x1b\[[0-9;]*m", "", out)

    def test_context_label_is_the_window_the_percentage_counts_against(self):
        for tokens, pct, size, label in [
            (75_629, 19, 1_000_000, "19%/400k(1M)"),   # auto-compact window
            (12_000, 3, 1_000_000, "3%/400k(1M)"),
            (87_500, 25, 1_000_000, "25%/350k(1M)"),
            (300_000, 30, 1_000_000, "30%/1M\n"),    # full window
            (15_000, 8, 200_000, "8%/200k\n"),
        ]:
            with self.subTest(tokens=tokens, pct=pct):
                self.assertIn(label, self.render_context(tokens, pct, size))

    def test_context_label_is_hidden_while_the_window_is_unknown(self):
        for tokens, pct, shown in [(0, None, "0%"), (0, 0, "0%"), (420_000, 100, "100%")]:
            with self.subTest(pct=pct):
                out = self.render_context(tokens, pct)
                self.assertIn(f"ctx {shown}", out)
                self.assertNotIn(f"{shown}/", out)

    def test_month_total_adds_other_sessions(self):
        self.write_state(billing_sessions={"older": 100.0})
        out = self.render(payload(cost={"total_cost_usd": 12.34}))
        self.assertIn(f"{sl.COST_ICON}112.34/mo", out)

    def test_missing_total_cost_keeps_stored_cost(self):
        self.write_state(billing_sessions={SID: 7.5})
        out = self.render(payload())
        self.assertEqual(self.read_state()["billing_sessions"], {SID: 7.5})
        self.assertIn(f"{sl.COST_ICON}7.50/mo", out)

    def test_render_keeps_synced_water_and_shows_it_once(self):
        self.write_state(billing_water={SID: 2.0})
        out = self.render(payload(cost={"total_cost_usd": 1.0}))
        self.assertEqual(self.read_state()["billing_water"], {SID: 2.0})
        self.assertEqual(out.count(sl.WATER_ICON), 1)
        self.assertIn(f"{sl.WATER_ICON}2.0L/mo", out)

    def test_no_cost_still_shows_month_water(self):
        self.write_state(billing_sessions={SID: 3.0}, billing_water={SID: 2.0})
        out = self.render(payload(cost={"total_cost_usd": 9.0}), "--no-cost")
        self.assertIn(f"{sl.WATER_ICON}2.0L/mo", out)
        self.assertNotIn(sl.COST_ICON, out)
        self.assertEqual(self.read_state()["billing_sessions"], {SID: 3.0})

    def write_session(self):
        """A transcript whose first request streams twice, with one subagent request."""
        first = {"input_tokens": 1_000, "output_tokens": 2_000}
        agent = {"input_tokens": 3_000, "output_tokens": 500}
        self.write_transcript(f"proj/{SID}.jsonl", [
            assistant("req1", "claude-opus-5-5", {"input_tokens": 1_000, "output_tokens": 1}),
            assistant("req1", "claude-opus-5-5", first),
        ])
        self.write_transcript(f"proj/{SID}/subagents/agent-a1.jsonl", [assistant("req2", "claude-fable-5-1", agent)])
        with open(os.path.join(self.transcripts, "proj", f"{SID}.jsonl"), "a") as f:
            f.write('{"type":"assistant","requestId":"req3","message":{"usage":')  # still being written
        return (sl._estimate_water_from_usage(first, "claude-opus-5-5")
                + sl._estimate_water_from_usage(agent, "claude-fable-5-1"))

    def test_session_water_comes_from_its_transcripts(self):
        expected = self.write_session()
        self.write_state(billing_sessions={SID: 1.0}, billing_water={"older": 5.0})
        out = self.render(payload(
            cost={"total_cost_usd": 1.0},
            transcript_path=os.path.join(self.transcripts, "proj", f"{SID}.jsonl"),
        ))
        self.assertAlmostEqual(self.read_state()["billing_water"][SID], expected)
        self.assertIn(f"{sl.COST_ICON}1.00{sl.RESET} {sl.DIM}{sl.WATER_ICON}{sl.fmt_water(expected)}", out)
        self.assertIn(f"{sl.WATER_ICON}{sl.fmt_water(5.0 + expected)}/mo", out)

    def write_copied_session(self, parent, continued):
        """SID's transcript starts with a request copied from parent."""
        request = {"input_tokens": 1_000, "output_tokens": 100}
        self.write_transcript(f"proj/{parent}.jsonl", [
            assistant("req1", "claude-opus-5-5", request, session_id=parent),
            cost_state(5.0, {}, session_id=parent),
        ] + ([{"type": "continued-in", "sessionId": parent, "continuedInSessionId": SID}] if continued else []))
        self.write_transcript(f"proj/{SID}.jsonl", [
            {**assistant("req1", "claude-opus-5-5", request), "session_id": parent},
            assistant("req2", "claude-opus-5-5", request),
        ])
        return os.path.join(self.transcripts, "proj", f"{SID}.jsonl")

    def test_continuation_replaces_the_session_it_continues(self):
        parent = "99999999-8888-7777-6666-555555555555"
        path = self.write_copied_session(parent, continued=True)
        self.write_state(billing_sessions={parent: 5.0, "other": 1.0}, billing_water={parent: 0.5, "other": 0.1})
        self.render(payload(cost={"total_cost_usd": 6.0}, transcript_path=path))
        state = self.read_state()
        self.assertEqual(state["billing_sessions"], {"other": 1.0, SID: 6.0})
        self.assertEqual(state["billing_water"].keys(), {"other", SID})

    def test_session_resumed_under_a_new_id_keeps_the_original(self):
        parent = "99999999-8888-7777-6666-555555555555"
        path = self.write_copied_session(parent, continued=False)
        self.write_state(billing_sessions={parent: 5.0})
        self.render(payload(cost={"total_cost_usd": 1.0}, transcript_path=path))
        self.assertEqual(self.read_state()["billing_sessions"], {parent: 5.0, SID: 1.0})

    def test_no_footprint_shows_and_stores_no_water(self):
        self.write_session()
        self.write_state(billing_sessions={SID: 1.0})
        out = self.render(payload(
            cost={"total_cost_usd": 1.0},
            transcript_path=os.path.join(self.transcripts, "proj", f"{SID}.jsonl"),
        ), "--no-water", "--no-energy", "--no-co2")
        for icon in (sl.WATER_ICON, sl.ENERGY_ICON, sl.CO2_ICON):
            self.assertNotIn(icon, out)
        self.assertEqual(self.read_state()["billing_water"], {})

    def sync_spawns(self):
        return [c for c in sl.subprocess.Popen.call_args_list if "--sync-background" in c.args[0]]

    def test_new_session_starts_one_background_sync(self):
        sl.BILLING_DAY = 15  # the period the render computes, on any date
        self.write_state(billing_sessions={"older": 1.0})
        self.render(payload(), "--billing-day", "15")
        self.render(payload())
        spawns = self.sync_spawns()
        self.assertEqual(len(spawns), 1)
        self.assertEqual(spawns[0].args[0][-3:], ["--sync-background", "--billing-day", "15"])

    def test_known_session_starts_no_sync(self):
        self.write_state(billing_sessions={SID: 1.0})
        self.render(payload(cost={"total_cost_usd": 2.0}))
        self.assertEqual(self.sync_spawns(), [])


class FormatTests(unittest.TestCase):
    def test_water_steps_from_milliliters_to_kiloliters(self):
        for liters, text in [
            (0, "0mL"), (0.0001, "1mL"), (0.605, "605mL"), (0.9996, "1000mL"),
            (1.0, "1.0L"), (7.74, "7.7L"), (99.96, "100.0L"), (150.4, "150L"), (1400, "1.4kL"),
        ]:
            self.assertEqual(sl.fmt_water(liters), text)

    def test_energy_steps_from_watt_hours_to_megawatt_hours(self):
        for kwh, text in [(0, "0Wh"), (0.177, "177Wh"), (12.34, "12.3kWh"), (400.4, "400kWh"), (2500, "2.5MWh")]:
            self.assertEqual(sl.fmt_energy(kwh), text)

    def test_co2_steps_from_grams_to_tonnes(self):
        for kg, text in [(0, "0g"), (0.062, "62g"), (1.25, "1.2kg"), (140.2, "140kg"), (1500, "1.5t")]:
            self.assertEqual(sl.fmt_co2(kg), text)


class FootprintTests(IsolatedTestCase):
    def test_readme_worked_example(self):
        # Fable 5.2: 10k plain input, 20k cache write, 120k cache read, 20k output
        water = sl.estimate_water_liters("claude-fable-5-2", 150_000, 20_000, 120_000, 20_000)
        kwh, co2 = sl.footprint(water)
        self.assertEqual((sl.fmt_water(water), sl.fmt_energy(kwh), sl.fmt_co2(co2)), ("494mL", "142Wh", "50g"))

    def render_session(self, *args):
        """Render SID, one request in its transcript, beside 4 L of water stored for another session."""
        self.write_transcript(f"proj/{SID}.jsonl", [assistant("req1", "claude-opus-5-5", {"output_tokens": 37_500})])
        self.write_state(billing_sessions={SID: 1.0}, billing_water={"older": 4.0})
        return self.render(payload(
            cost={"total_cost_usd": 1.0},
            transcript_path=os.path.join(self.transcripts, "proj", f"{SID}.jsonl"),
        ), *args)

    def test_session_and_month_show_water_energy_and_co2(self):
        out = self.render_session()
        water = self.read_state()["billing_water"][SID]
        kwh, co2 = sl.footprint(water)
        self.assertIn(f"{sl.WATER_ICON}{sl.fmt_water(water)} {sl.ENERGY_ICON}{sl.fmt_energy(kwh)} "
                      f"{sl.CO2_ICON}{sl.fmt_co2(co2)}{sl.RESET}", out)
        kwh, co2 = sl.footprint(4.0 + water)
        self.assertIn(f"{sl.WATER_ICON}{sl.fmt_water(4.0 + water)}/mo {sl.ENERGY_ICON}{sl.fmt_energy(kwh)}/mo "
                      f"{sl.CO2_ICON}{sl.fmt_co2(co2)}/mo", out)

    def test_no_water_keeps_energy_and_co2(self):
        out = self.render_session("--no-water")
        self.assertNotIn(sl.WATER_ICON, out)
        self.assertEqual(out.count(sl.ENERGY_ICON), 2)
        self.assertEqual(out.count(sl.CO2_ICON), 2)
        self.assertIn(SID, self.read_state()["billing_water"])

    def test_no_energy_and_no_co2_keep_water(self):
        out = self.render_session("--no-energy", "--no-co2")
        self.assertEqual(out.count(sl.WATER_ICON), 2)
        self.assertNotIn(sl.ENERGY_ICON, out)
        self.assertNotIn(sl.CO2_ICON, out)

    def test_nerd_icons_replace_the_emoji(self):
        out = self.render_session("--icons=nerd")
        for emoji, glyph in zip(sl.ICON_SETS["emoji"], sl.NERD_GLYPHS):
            self.assertNotIn(emoji, out)
            self.assertIn(f"{glyph} ", out)
        self.render_session()
        self.assertEqual(sl.WATER_ICON, "💧")

    def test_colored_nerd_icons_return_to_dim_text(self):
        out = self.render_session("--icons=nerd-color")
        self.assertIn(f"{sl.RESET}{sl.BLUE}{sl.NERD_GLYPHS[1]} {sl.RESET}{sl.DIM}", out)
        self.assertIn(f"{sl.RESET}{sl.NERD_GLYPHS[3]} {sl.RESET}{sl.DIM}", out)

    def test_colored_nerd_icons_take_the_ribbon_palette(self):
        out = self.render_session("--icons=nerd-color", "--powerline", "--powerline-theme=dark")
        water = sl.POWERLINE_PALETTES["dark"]["fg"][sl.BLUE]
        self.assertIn(f"{sl._truecolor_fg(*water)}{sl.NERD_GLYPHS[1]} ", out)


def assistant(request_id, model, usage, session_id=SID):
    return {
        "type": "assistant",
        "requestId": request_id,
        "sessionId": session_id,
        "timestamp": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "message": {"model": model, "usage": usage},
    }


class SyncTests(IsolatedTestCase):
    def test_keeps_last_streaming_update_per_request(self):
        final = {"input_tokens": 10, "output_tokens": 100}
        self.write_transcript(f"proj/{SID}.jsonl", [
            assistant("req1", "claude-opus-5-5", {"input_tokens": 10, "output_tokens": 1}),
            assistant("req1", "claude-opus-5-5", final),
        ])
        sl.sync_historical_costs()
        self.assertAlmostEqual(
            self.read_state()["billing_sessions"][SID],
            sl._estimate_cost_from_usage(final, "claude-opus-5-5"),
        )

    def test_prices_cache_by_model_rate_and_write_duration(self):
        usage = {
            "input_tokens": 1_000,
            "output_tokens": 2_000,
            "cache_read_input_tokens": 1_000_000,
            "cache_creation_input_tokens": 30_000,
            "cache_creation": {"ephemeral_5m_input_tokens": 10_000, "ephemeral_1h_input_tokens": 20_000},
        }
        # Opus 5.5: $4 input, $20 output, $0.20 cache read, $5 5m write, $8 1h write
        expected = (1_000 * 4 + 2_000 * 20 + 1_000_000 * 0.2 + 10_000 * 5 + 20_000 * 8) / 1e6
        self.assertAlmostEqual(sl._estimate_cost_from_usage(usage, "claude-opus-5-5"), expected)

    def test_cache_writes_without_split_count_as_one_hour(self):
        usage = {"input_tokens": 0, "output_tokens": 0, "cache_creation_input_tokens": 1_000_000}
        self.assertAlmostEqual(sl._estimate_cost_from_usage(usage, "claude-fable-5-2"), 16.0)

    def test_adds_advisor_tokens_at_the_advisors_model(self):
        # Top-level usage sums only the "message" iterations.
        usage = {
            "input_tokens": 0,
            "output_tokens": 1_000,
            "iterations": [
                {"type": "message", "input_tokens": 0, "output_tokens": 1_000},
                {"type": "advisor_message", "model": "claude-fable-5-2", "input_tokens": 100_000, "output_tokens": 2_000},
            ],
        }
        # Opus output $20, Fable input $8 and output $40
        expected = (1_000 * 20 + 100_000 * 8 + 2_000 * 40) / 1e6
        self.assertAlmostEqual(sl._estimate_cost_from_usage(usage, "claude-opus-5-5"), expected)
        self.assertGreater(
            sl._estimate_water_from_usage(usage, "claude-opus-5-5"),
            sl._estimate_water_from_usage({"output_tokens": 1_000}, "claude-opus-5-5"),
        )

    def test_includes_subagent_transcripts(self):
        main_usage = {"input_tokens": 1_000, "output_tokens": 100}
        agent_usage = {"input_tokens": 2_000, "output_tokens": 300}
        self.write_transcript(f"proj/{SID}.jsonl", [assistant("req1", "claude-opus-5-5", main_usage)])
        self.write_transcript(f"proj/{SID}/subagents/agent-a1.jsonl", [assistant("req2", "claude-fable-5-1", agent_usage)])
        sl.sync_historical_costs()
        self.assertAlmostEqual(
            self.read_state()["billing_sessions"][SID],
            sl._estimate_cost_from_usage(main_usage, "claude-opus-5-5")
            + sl._estimate_cost_from_usage(agent_usage, "claude-fable-5-1"),
        )


def cost_state(total, model_usage, session_id=SID):
    return {"type": "cost-state", "sessionId": session_id, "totalCostUSD": total, "modelUsage": model_usage}


class SyncCostStateTests(IsolatedTestCase):
    def test_uses_claude_codes_session_total_over_token_pricing(self):
        model_usage = {"claude-opus-5-5": {
            "inputTokens": 1_000, "outputTokens": 2_000,
            "cacheReadInputTokens": 100_000, "cacheCreationInputTokens": 5_000, "costUSD": 9.5,
        }}
        self.write_transcript(f"proj/{SID}.jsonl", [
            assistant("req1", "claude-opus-5-5", {"input_tokens": 10, "output_tokens": 100}),
            cost_state(4.0, {}),
            cost_state(9.5, model_usage),
        ])
        self.write_transcript(f"proj/{SID}/subagents/agent-a1.jsonl", [
            assistant("req2", "claude-opus-5-5", {"input_tokens": 10, "output_tokens": 100}),
        ])
        sl.sync_historical_costs()
        state = self.read_state()
        self.assertEqual(state["billing_sessions"], {SID: 9.5})
        self.assertAlmostEqual(state["billing_water"][SID], sl._estimate_water_from_usage({
            "input_tokens": 1_000, "output_tokens": 2_000,
            "cache_read_input_tokens": 100_000, "cache_creation_input_tokens": 5_000,
        }, "claude-opus-5-5"))

    def test_continued_session_counts_once(self):
        child = "99999999-8888-7777-6666-555555555555"
        self.write_transcript(f"proj/{SID}.jsonl", [
            assistant("req1", "claude-fable-5-1", {"input_tokens": 1_000, "output_tokens": 100}),
            cost_state(5.0, {}),
            {"type": "continued-in", "sessionId": SID, "continuedInSessionId": child},
        ])
        # The continuation copies the parent's requests, and its total includes the parent's cost.
        self.write_transcript(f"proj/{child}.jsonl", [
            assistant("req1", "claude-fable-5-1", {"input_tokens": 1_000, "output_tokens": 100}, session_id=child),
            assistant("req2", "claude-fable-5-1", {"input_tokens": 1_000, "output_tokens": 100}, session_id=child),
            cost_state(6.0, {}, session_id=child),
        ])
        self.write_state(billing_sessions={SID: 5.0})
        sl.sync_historical_costs()
        self.assertEqual(self.read_state()["billing_sessions"], {child: 6.0})

    def test_open_continuation_with_a_stored_total_replaces_its_parent(self):
        child = "99999999-8888-7777-6666-555555555555"
        self.write_transcript(f"proj/{SID}.jsonl", [
            assistant("req1", "claude-fable-5-1", {"input_tokens": 1_000, "output_tokens": 100}),
            cost_state(5.0, {}),
            {"type": "continued-in", "sessionId": SID, "continuedInSessionId": child},
        ])
        self.write_transcript(f"proj/{child}.jsonl", [
            assistant("req1", "claude-fable-5-1", {"input_tokens": 1_000, "output_tokens": 100}, session_id=child),
            assistant("req2", "claude-fable-5-1", {"input_tokens": 1_000, "output_tokens": 100}, session_id=child),
        ])
        self.write_state(billing_sessions={child: 6.0})
        sl.sync_historical_costs()
        self.assertEqual(self.read_state()["billing_sessions"], {child: 6.0})

    def test_keeps_this_periods_sessions_it_cannot_find(self):
        self.write_state(billing_sessions={"deleted": 4.0}, billing_water={"deleted": 1.5, "water-only": 0.5})
        sl.sync_historical_costs()
        state = self.read_state()
        self.assertEqual(state["billing_sessions"], {"deleted": 4.0})
        self.assertEqual(state["billing_water"], {"deleted": 1.5, "water-only": 0.5})

    def test_drops_sessions_of_an_earlier_period(self):
        self.write_state(billing_period="2000-01", billing_sessions={"old": 4.0}, billing_water={"old": 1.5})
        sl.sync_historical_costs()
        state = self.read_state()
        self.assertEqual((state["billing_sessions"], state["billing_water"]), ({}, {}))

    def test_keeps_the_status_lines_larger_cost_until_a_cost_state(self):
        ended = "99999999-8888-7777-6666-555555555555"
        self.write_transcript(f"proj/{SID}.jsonl", [
            assistant("req1", "claude-opus-5-5", {"input_tokens": 10, "output_tokens": 100}),
        ])
        self.write_transcript(f"proj/{ended}.jsonl", [
            assistant("req2", "claude-opus-5-5", {"input_tokens": 10, "output_tokens": 100}, session_id=ended),
            cost_state(3.0, {}, session_id=ended),
        ])
        self.write_state(billing_sessions={SID: 50.0, ended: 40.0}, billing_water={SID: 7.0})
        sl.sync_historical_costs()
        state = self.read_state()
        self.assertEqual(state["billing_sessions"], {SID: 50.0, ended: 3.0})
        self.assertEqual(state["billing_water"][SID], 7.0)

    def test_resumed_session_keeps_the_status_lines_larger_cost(self):
        request = {"input_tokens": 10, "output_tokens": 100}
        self.write_transcript(f"proj/{SID}.jsonl", [
            assistant("req1", "claude-opus-5-5", request),
            cost_state(5.0, {"claude-opus-5-5": {"inputTokens": 10, "outputTokens": 100}}),
            assistant("req2", "claude-opus-5-5", request),
        ])
        # Subagent requests come after the cost-state in scan order, not in time.
        self.write_transcript(f"proj/{SID}/subagents/agent-a1.jsonl", [assistant("req3", "claude-opus-5-5", request)])
        self.write_state(billing_sessions={SID: 8.0})
        sl.sync_historical_costs()
        self.assertEqual(self.read_state()["billing_sessions"], {SID: 8.0})

    def test_session_resumed_and_ended_again_uses_its_last_cost_state(self):
        request = {"input_tokens": 10, "output_tokens": 100}
        self.write_transcript(f"proj/{SID}.jsonl", [
            assistant("req1", "claude-opus-5-5", request),
            cost_state(5.0, {}),
            assistant("req2", "claude-opus-5-5", request),
            cost_state(7.0, {}),
        ])
        self.write_transcript(f"proj/{SID}/subagents/agent-a1.jsonl", [assistant("req3", "claude-opus-5-5", request)])
        self.write_state(billing_sessions={SID: 9.0})
        sl.sync_historical_costs()
        self.assertEqual(self.read_state()["billing_sessions"], {SID: 7.0})

    def test_background_sync_skips_the_pricing_fetch(self):
        self.write_transcript(f"proj/{SID}.jsonl", [
            assistant("req1", "claude-opus-5-5", {"input_tokens": 10, "output_tokens": 100}),
            cost_state(2.0, {}),
        ])
        with mock.patch.object(sys, "argv", ["claude-counter", "--sync-background"]), \
                mock.patch.object(sl.urllib.request, "urlopen", side_effect=AssertionError("network")):
            sl.main()
        self.assertEqual(self.read_state()["billing_sessions"], {SID: 2.0})


class PricingTests(IsolatedTestCase):
    def test_fetch_stores_litellm_cache_rates(self):
        litellm = {
            "claude-haiku-5-5": {
                "input_cost_per_token": 1e-07,
                "output_cost_per_token": 5e-07,
                "cache_read_input_token_cost": 1e-08,
                "cache_creation_input_token_cost": 1.25e-07,
                "cache_creation_input_token_cost_above_1hr": 2e-07,
            },
        }
        response = mock.MagicMock()
        response.__enter__.return_value.read.return_value = json.dumps(litellm).encode()
        with mock.patch.object(sl.urllib.request, "urlopen", return_value=response):
            self.assertTrue(sl.fetch_and_update_pricing(force=True))
        with open(sl.PRICING_CACHE_FILE) as f:
            self.assertEqual(json.load(f)["pricing"]["haiku"], [0.1, 0.5, 0.01, 0.125, 0.2])
        self.assertEqual(sl.API_PRICING["haiku"], (0.1, 0.5, 0.01, 0.125, 0.2))

    def test_stale_cache_refreshes_in_a_detached_child_once_per_backoff(self):
        sl._maybe_spawn_pricing_refresh()
        sl._maybe_spawn_pricing_refresh()
        sl.subprocess.Popen.assert_called_once()
        self.assertEqual(sl.subprocess.Popen.call_args.args[0][1:], ["-m", "claude_counter.statusline", "--refresh-pricing"])

    def test_fresh_cache_spawns_nothing(self):
        with open(sl.PRICING_CACHE_FILE, "w") as f:
            json.dump({"pricing": {}, "_cached_at": sl.time.time()}, f)
        sl._maybe_spawn_pricing_refresh()
        sl.subprocess.Popen.assert_not_called()

    def test_load_ignores_entries_without_cache_rates(self):
        with open(sl.PRICING_CACHE_FILE, "w") as f:
            json.dump({"pricing": {"opus": [9.0, 9.0]}}, f)
        self.assertEqual(sl._load_pricing()["opus"], sl.FALLBACK_PRICING["opus"])


class RateLimitTests(IsolatedTestCase):
    def setUp(self):
        super().setUp()
        self.now = datetime.now(timezone.utc).timestamp()

    def window(self, pct, hours_left):
        return {"used_percentage": pct, "resets_at": int(self.now + hours_left * 3600)}

    def segments(self, rate_limits=None, *args):
        """The 5h and 7d segments as [label, percent, reset time], without colors."""
        extra = {} if rate_limits is None else {"rate_limits": rate_limits}
        out = re.sub(r"\033\[[0-9;]*m", "", self.render(payload(**extra), "--style=off", "--no-pct-color", *args))
        return [s.split() for s in out.split("●") if s.split()[:1] in (["5h"], ["7d"])]

    def test_shows_reported_windows(self):
        segs = self.segments({"five_hour": self.window(42, 2), "seven_day": self.window(7, 50)})
        self.assertEqual([s[:2] for s in segs], [["5h", "42%"], ["7d", "7%"]])
        self.assertTrue(all(len(s) == 3 for s in segs))

    def test_shows_a_reported_window_at_zero(self):
        segs = self.segments({"five_hour": self.window(0, 5), "seven_day": self.window(7, 50)})
        self.assertEqual(segs[0][:2], ["5h", "0%"])

    def test_hides_a_5h_window_never_reported(self):
        self.assertEqual([s[:2] for s in self.segments({"seven_day": self.window(7, 50)})], [["7d", "7%"]])

    def test_no_hide_absent_5h_shows_infinity(self):
        segs = self.segments({"seven_day": self.window(7, 50)}, "--no-hide-absent-5h")
        self.assertEqual(segs[0], ["5h", "∞"])

    def test_hides_a_7d_window_never_reported(self):
        self.assertEqual([s[0] for s in self.segments({"five_hour": self.window(42, 2)})], ["5h"])

    def test_shows_nothing_without_rate_limits(self):
        self.assertEqual(self.segments(), [])

    def test_remembers_each_reported_reset(self):
        five, seven = self.window(42, 2), self.window(7, 50)
        self.segments({"five_hour": five, "seven_day": seven})
        self.assertEqual(
            self.read_state()["rate_limit_resets"],
            {"five_hour": five["resets_at"], "seven_day": seven["resets_at"]},
        )

    def test_shows_a_reset_5h_window_at_zero(self):
        self.write_state(rate_limit_resets={"five_hour": self.now - 3600})
        segs = self.segments({"seven_day": self.window(7, 50)})
        self.assertEqual(segs[0], ["5h", "0%"])

    def test_shows_reset_windows_without_rate_limits(self):
        self.write_state(rate_limit_resets={"five_hour": self.now - 60, "seven_day": self.now - 60})
        self.assertEqual(self.segments(), [["5h", "0%"], ["7d", "0%"]])

    def test_forgets_a_reset_one_window_length_later(self):
        self.write_state(rate_limit_resets={"five_hour": self.now - 5 * 3600 - 60, "seven_day": self.now - 7 * 86400 - 60})
        self.assertEqual(self.segments(), [])

    def test_hides_an_absent_window_before_its_reset(self):
        self.write_state(rate_limit_resets={"five_hour": self.now + 3600})
        self.assertEqual([s[0] for s in self.segments({"seven_day": self.window(7, 50)})], ["7d"])


class GitSegmentTests(IsolatedTestCase):
    WORKTREE = ("repo.feature-x", "repo")

    def line(self, branch, worktree=(None, None), session_name=None, wt_symbols=None, *args):
        """The rendered line without colors.

        wt_symbols is what `wt list statusline` reports; None means wt is not installed.
        """
        def run(cmd, **kwargs):
            if wt_symbols is None:
                raise FileNotFoundError(cmd[0])
            out = json.dumps({"schema": 2, "items": [{"display": {"symbols": wt_symbols}}]})
            return sl.subprocess.CompletedProcess(cmd, 0, out, "")

        extra = {"session_name": session_name} if session_name else {}
        with mock.patch.object(sl, "get_git_branch", return_value=branch), \
                mock.patch.object(sl, "get_git_worktree", return_value=worktree), \
                mock.patch.object(sl, "get_git_short_sha", return_value="abc1234"), \
                mock.patch.object(sl.subprocess, "run", side_effect=run) as self.run_mock:
            return re.sub(r"\033\[[0-9;]*m", "", self.render(payload(**extra), "--git", "--style=off", *args))

    def segments(self, *args, **kwargs):
        """The segments before the model, as lists of words."""
        segs = [s.split() for s in self.line(*args, **kwargs).split("●")]
        return segs[:next(i for i, s in enumerate(segs) if "Opus" in s)]

    def test_main_checkout_shows_its_branch(self):
        self.assertEqual(self.segments("main"), [["app"], ["main"]])

    def test_worktree_shows_the_repo_name(self):
        self.assertEqual(self.segments("feature/x", self.WORKTREE), [["repo"], ["feature/x"]])

    def test_session_name_hides_the_branch_its_worktree_is_named_for(self):
        self.assertEqual(self.segments("feature/x", self.WORKTREE, "fix-x"), [["repo", "fix-x"]])

    def test_worktree_on_another_branch_shows_it(self):
        self.assertEqual(self.segments("other", self.WORKTREE, "fix-x"), [["repo", "fix-x"], ["other"]])

    def test_detached_head_shows_its_short_sha(self):
        self.assertEqual(self.segments("HEAD", self.WORKTREE, "fix-x"), [["repo", "fix-x"], ["abc1234"]])

    def test_wt_status_follows_a_shown_branch(self):
        self.assertEqual(self.segments("feature/x", self.WORKTREE, wt_symbols="!?↑"), [["repo"], ["feature/x", "!?↑"]])
        self.run_mock.assert_called_once()
        self.assertEqual(
            self.run_mock.call_args.args[0],
            ["wt", "--config-set", "list.json-schema=2", "list", "statusline", "--format=json"],
        )
        self.assertEqual(self.run_mock.call_args.kwargs["cwd"], "/tmp/app")

    def test_wt_status_follows_the_badges_when_the_branch_is_hidden(self):
        self.assertEqual(self.segments("feature/x", self.WORKTREE, "fix-x", "!?↑"), [["repo", "fix-x"], ["!?↑"]])

    def test_wt_status_follows_a_detached_head(self):
        self.assertEqual(self.segments("HEAD", self.WORKTREE, "fix-x", "⊘↑"), [["repo", "fix-x"], ["abc1234", "⊘↑"]])

    def test_wt_status_shares_the_branch_segment_in_powerline(self):
        line = self.line("feature/x", self.WORKTREE, None, "!?↑", "--powerline")
        self.assertTrue(line.startswith(f" repo {sl.POWERLINE_ARROW} feature/x !?↑ {sl.POWERLINE_SOFT_ARROW}"), line)

    def test_clean_worktree_adds_no_status(self):
        self.assertEqual(self.segments("feature/x", self.WORKTREE, "fix-x", ""), [["repo", "fix-x"]])

    def test_main_checkout_runs_no_wt(self):
        self.assertEqual(self.segments("main", wt_symbols="^|"), [["app"], ["main"]])
        self.run_mock.assert_not_called()


if __name__ == "__main__":
    unittest.main()
