import contextlib
import importlib.util
import io
import json
import tempfile
import unittest
import xml.etree.ElementTree as ET
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SPEC = importlib.util.spec_from_file_location("generate", ROOT / "scripts" / "generate.py")
generate = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(generate)

NOW = datetime(2026, 12, 4, 6, 0, tzinfo=timezone.utc)
SEED = {
    "refreshed_at": "2026-12-01T00:00:00+00:00",
    "policai": {
        "policies": 10,
        "court_requirements": 20,
        "developments": 30,
        "jurisdictions": 4,
        "updated": "2026-11-30",
    },
    "legal_skills": {"skills": 40, "areas": 5, "updated": "2026-11-29"},
    "contributions": {"weeks": [1] * 52},
}


def fake_fetch(url, payload=None):
    if url.endswith("/graphql"):
        start = date(2025, 12, 1)
        days = [
            {"date": (start + timedelta(days=n)).isoformat(), "contributionCount": 2}
            for n in range(369)
        ]
        calendar = {"weeks": [{"contributionDays": days}]}
        return {"data": {"user": {"contributionsCollection": {"contributionCalendar": calendar}}}}
    replies = {
        "data/policies.json": [{"jurisdiction": "federal"}, {"jurisdiction": "nsw"}],
        "data/court-requirements.json": [{}, {}, {}],
        "data/developments.json": [{"jurisdiction": "nsw"}, {"jurisdiction": "vic"}],
        "public/data/meta.json": {
            "lastCollectedAt": "2026-12-03T23:00:00.000Z",
            "lastReviewedAt": "2026-12-02T01:00:00.000Z",
        },
        "skills.json": {"sources": {"a": {}, "b": {}, "c": {}, "d": {}}},
        "catalog.json": {"areas": [1, 2]},
        "commits/main": {"commit": {"committer": {"date": "2026-11-23T06:47:28Z"}}},
        "repos/l0cka/policai": {"pushed_at": "2026-11-20T00:00:00Z"},
    }
    for suffix, reply in replies.items():
        if url.endswith(suffix):
            return reply
    raise AssertionError(url)


def failing(*suffixes, replacement=None):
    def fetch(url, payload=None):
        if url.endswith(suffixes):
            if replacement is not None:
                return replacement
            raise OSError("upstream down")
        return fake_fetch(url, payload)

    return fetch


def quiet_refresh(previous, fetch, now=NOW):
    log = io.StringIO()
    with contextlib.redirect_stderr(log):
        result = generate.refresh(previous, fetch, now)
    return result, log.getvalue()


def visible_text(svg):
    return " | ".join(node.text or "" for node in ET.fromstring(svg).iter() if node.tag.endswith("}text"))


class RenderTests(unittest.TestCase):
    def setUp(self):
        self.assets = generate.render(SEED)

    def test_every_asset_is_well_formed_860_wide_svg(self):
        self.assertEqual(8, len(self.assets))
        for name, svg in self.assets.items():
            root = ET.fromstring(svg)
            self.assertEqual("860", root.get("width"), name)
            self.assertTrue(root.get("viewBox").startswith("0 0 860 "), name)

    def test_each_theme_uses_only_its_own_tokens(self):
        for theme, other in (("dark", "light"), ("light", "dark")):
            for name, svg in self.assets.items():
                if not name.endswith(f"-{theme}.svg"):
                    continue
                self.assertIn(generate.THEMES[theme]["bg"], svg, name)
                for colour in generate.THEMES[other].values():
                    self.assertNotIn(colour, svg, name)

    def test_palette_matches_the_specification(self):
        self.assertEqual(
            ["#181b1a", "#202620", "#e0e2d5", "#abb3a7", "#b8cf87", "#3b443c"],
            list(generate.THEMES["dark"].values()),
        )
        self.assertEqual(
            ["#f5f3eb", "#eceee3", "#282b26", "#596150", "#426333", "#bec4b5"],
            list(generate.THEMES["light"].values()),
        )

    def test_every_asset_disables_motion_when_reduced(self):
        for name, svg in self.assets.items():
            self.assertIn("@media (prefers-reduced-motion:reduce){*{animation:none!important}}", svg, name)

    def test_assets_load_nothing_external(self):
        for name, svg in self.assets.items():
            for token in ("@import", "url(", "href=", "<script"):
                self.assertNotIn(token, svg, name)

    def test_counters_and_colophon(self):
        self.assertIn("60 records · 4 jurisdictions · updated 2026-11-30", visible_text(self.assets["card-policai-dark.svg"]))
        self.assertIn("40 skills · 5 practice areas · updated 2026-11-29", visible_text(self.assets["card-legal-skills-light.svg"]))
        activity = visible_text(self.assets["activity-dark.svg"])
        self.assertIn("52 contributions (52w)", activity)
        self.assertIn("SYDNEY · REFRESHED 2026-12-01 11:00 AEDT", activity)

    def test_colophon_uses_standard_time_in_winter(self):
        svg = generate.activity("dark", [1] * 52, "2026-07-01T00:00:00+00:00")
        self.assertIn("2026-07-01 10:00 AEST", visible_text(svg))

    def test_markup_in_data_is_escaped(self):
        hostile = '<script>&"'
        data = dict(SEED["policai"], updated=hostile)
        svg = generate.policai_card("dark", data)
        root = ET.fromstring(svg)
        self.assertNotIn("<script", svg)
        self.assertIn(hostile, root.get("aria-label"))
        self.assertIn(hostile, visible_text(svg))


class RefreshTests(unittest.TestCase):
    def test_live_values_replace_the_snapshot(self):
        result, log = quiet_refresh(SEED, fake_fetch)
        self.assertEqual("", log)
        self.assertEqual(
            {"policies": 2, "court_requirements": 3, "developments": 2, "jurisdictions": 3, "updated": "2026-12-04"},
            result["policai"],
        )
        self.assertEqual({"skills": 4, "areas": 2, "updated": "2026-11-23"}, result["legal_skills"])
        self.assertEqual([14] * 52, result["contributions"]["weeks"])
        self.assertEqual("2026-12-04T06:00:00+00:00", result["refreshed_at"])

    def test_one_failed_source_keeps_only_its_metric(self):
        result, log = quiet_refresh(SEED, failing("data/court-requirements.json"))
        self.assertEqual(20, result["policai"]["court_requirements"])
        self.assertEqual(2, result["policai"]["policies"])
        self.assertIn("policai.court_requirements fetch failed", log)

    def test_empty_upstream_never_renders_zero(self):
        result, _ = quiet_refresh(SEED, failing("skills.json", replacement={"sources": {}}))
        self.assertEqual(40, result["legal_skills"]["skills"])

    def test_contribution_error_reply_keeps_last_weeks(self):
        result, _ = quiet_refresh(SEED, failing("/graphql", replacement={"errors": ["rate limited"]}))
        self.assertEqual([1] * 52, result["contributions"]["weeks"])

    def test_policai_date_falls_back_to_push_date(self):
        result, _ = quiet_refresh(SEED, failing("public/data/meta.json"))
        self.assertEqual("2026-11-20", result["policai"]["updated"])

    def test_failure_without_a_snapshot_value_is_fatal(self):
        with self.assertRaises(RuntimeError):
            quiet_refresh({}, failing("skills.json"))

    def test_timestamp_holds_when_nothing_changes(self):
        first, _ = quiet_refresh(SEED, fake_fetch)
        second, _ = quiet_refresh(first, fake_fetch, NOW + timedelta(days=1))
        self.assertEqual(first, second)


class CommandTests(unittest.TestCase):
    def test_from_snapshot_is_offline_and_deterministic(self):
        def offline(url, payload=None):
            raise AssertionError("network used")

        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            (root / "data").mkdir()
            source = json.dumps(SEED)
            (root / "data" / "snapshot.json").write_text(source)
            runs = []
            for _ in range(2):
                generate.main(["--from-snapshot", "--root", directory], fetch=offline)
                runs.append({p.name: p.read_bytes() for p in (root / "assets").iterdir()})
            self.assertEqual(runs[0], runs[1])
            self.assertEqual(source, (root / "data" / "snapshot.json").read_text())

    def test_committed_assets_match_committed_snapshot(self):
        snapshot = json.loads((ROOT / "data" / "snapshot.json").read_text(encoding="utf-8"))
        for name, svg in generate.render(snapshot).items():
            self.assertEqual(svg, (ROOT / "assets" / name).read_text(encoding="utf-8"), name)

    def test_readme_references_every_asset(self):
        readme = (ROOT / "README.md").read_text(encoding="utf-8")
        for name in generate.render(SEED):
            self.assertIn(f"assets/{name}", readme)


if __name__ == "__main__":
    unittest.main()
