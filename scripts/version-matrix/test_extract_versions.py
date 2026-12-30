import importlib.util
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).parent
spec = importlib.util.spec_from_file_location("extract_versions", HERE / "extract-versions.py")
extract_versions = importlib.util.module_from_spec(spec)
spec.loader.exec_module(extract_versions)
Extractor = extract_versions.VersionMatrixExtractor


class LineLatestTest(unittest.TestCase):
    def test_exact_pin_behind_the_newest_tag_of_its_major(self):
        tags = ["17.12", "17.13", "17", "17-alpine", "17.13-bookworm", "18.1", "9.6.17"]
        self.assertEqual(Extractor._line_latest("17.12", 1, tags), ("17.13", "behind"))

    def test_exact_pin_on_the_newest_patch_of_its_minor(self):
        tags = ["7.0.49", "7.0.50", "7.0", "8.0.3", "7.0.50-jammy"]
        self.assertEqual(Extractor._line_latest("7.0.50", 2, tags), ("7.0.50", "up to date"))

    def test_floating_line_tag_with_a_variant_suffix_is_up_to_date(self):
        tags = ["3.2.8-bookworm", "3.2.9-bookworm", "3.2.9-alpine", "3.2-bookworm", "3.3.1-bookworm"]
        self.assertEqual(Extractor._line_latest("3.2-bookworm", 2, tags), ("3.2.9-bookworm", "up to date"))

    def test_frozen_variant_compares_within_itself(self):
        tags = ["3.2.3-bookworm", "3.2-bookworm", "3.2.31-trixie", "3.2.31", "3.3.21-trixie"]
        self.assertEqual(Extractor._line_latest("3.2-bookworm", 2, tags), ("3.2.3-bookworm", "up to date"))

    def test_prerelease_tag_is_not_a_release(self):
        tags = ["8.3.0-rc1", "8.3.0-beta2", "8.2.4", "8.2.4-jammy"]
        self.assertEqual(Extractor._line_latest("8.2.4", 1, tags), ("8.2.4", "up to date"))

    def test_no_tag_of_the_line(self):
        self.assertEqual(Extractor._line_latest("17.12", 1, ["18.1", "latest"]), (None, None))

    def test_not_a_version(self):
        self.assertEqual(Extractor._line_latest("latest", 1, ["17.12"]), (None, None))


class NewestPublishedCommitTest(unittest.TestCase):
    def setUp(self):
        self.extractor = Extractor(HERE.parent.parent)

    def commits(self, dates):
        return lambda path, allow_missing=False: (
            {"commit": {"committer": {"date": dates[path.rsplit("/", 1)[1]]}}}
            if path.rsplit("/", 1)[1] in dates else None)

    def test_newest_by_commit_date_ignoring_other_tags(self):
        tags = ["aaa1111", "bbb2222", "sha256-0123456789abcdef", "latest", "ccc3333"]
        dates = {"aaa1111": "2025-12-10T00:00:00Z", "bbb2222": "2026-01-05T00:00:00Z",
                 "ccc3333": "2025-06-01T00:00:00Z"}
        with mock.patch.object(Extractor, "_get_registry_tags", return_value=tags), \
                mock.patch.object(self.extractor, "_github_get", side_effect=self.commits(dates)):
            self.assertEqual(self.extractor._get_newest_published_commit("ghcr.io/o/i:aaa1111", "o/r"),
                             "bbb2222")

    def test_tag_that_is_not_a_commit_of_the_repo(self):
        with mock.patch.object(Extractor, "_get_registry_tags", return_value=["ddd4444"]), \
                mock.patch.object(self.extractor, "_github_get", side_effect=self.commits({})):
            self.assertIsNone(self.extractor._get_newest_published_commit("ghcr.io/o/i:ddd4444", "o/r"))


class ExtraImageTest(unittest.TestCase):
    def setUp(self):
        self.extractor = Extractor(HERE.parent.parent)

    def test_registry_mode_behind_a_newer_build_is_pinned_with_its_reason(self):
        spec = {"name": "agglayer-e2e", "commit_repo": "agglayer/e2e", "registry": True}
        with mock.patch.object(self.extractor, "_get_newest_published_commit", return_value="fd85ae9"):
            component = self.extractor._extra_image("test_runner_image", "ghcr.io/agglayer/e2e:dda31ee", spec)
        self.assertEqual((component.version, component.latest_version, component.status),
                         ("dda31ee", "fd85ae9", "pinned"))
        self.assertIn("no longer publishes images", component.pin_reason)
        self.assertEqual(component.latest_version_source_url, "https://github.com/agglayer/e2e/commit/fd85ae9")

    def test_registry_mode_pin_on_the_newest_build_keeps_its_reason(self):
        spec = {"name": "agglayer-e2e", "commit_repo": "agglayer/e2e", "registry": True}
        with mock.patch.object(self.extractor, "_get_newest_published_commit", return_value="fd85ae9"):
            component = self.extractor._extra_image("test_runner_image", "ghcr.io/agglayer/e2e:fd85ae9", spec)
        self.assertEqual(component.status, "pinned")
        self.assertIn("no longer publishes images", component.pin_reason)

    def test_registry_mode_on_the_only_published_build(self):
        spec = {"name": "bridge-hub-api", "commit_repo": "agglayer/agglayer-bridge-hub-api", "registry": True}
        with mock.patch.object(self.extractor, "_get_newest_published_commit", return_value="2a71905"):
            component = self.extractor._extra_image(
                "bridge_hub_api_image", "ghcr.io/0xpolygon/kurtosis-cdk-bridge-hub-api:2a71905", spec)
        self.assertEqual((component.latest_version, component.status), ("2a71905", "up to date"))

    def test_line_mode(self):
        spec = {"name": "postgres", "line": 1}
        with mock.patch.object(Extractor, "_get_docker_hub_tags", return_value=["17.12", "17.13"]) as tags:
            component = self.extractor._extra_image("db_image", "postgres:17.12", spec)
        tags.assert_called_once_with("postgres:17.12", "17.12", 1)
        self.assertEqual((component.latest_version, component.status), ("17.13", "behind"))
        self.assertEqual(component.latest_version_source_url, "https://hub.docker.com/_/postgres/tags?name=17.13")
        self.assertEqual(component.version_source_url, "https://hub.docker.com/_/postgres/tags?name=17.12")

    def test_note_is_shown_after_the_status_of_its_variant_only(self):
        spec = {"name": "haproxy", "line": 2, "note": ("-bookworm", "frozen")}
        with mock.patch.object(Extractor, "_get_docker_hub_tags", return_value=["3.2.3-bookworm", "3.2.31-trixie"]):
            bookworm = self.extractor._extra_image("zkevm_bridge_proxy_image", "haproxy:3.2-bookworm", spec)
            trixie = self.extractor._extra_image("zkevm_bridge_proxy_image", "haproxy:3.2-trixie", spec)
        self.assertEqual((bookworm.latest_version, bookworm.status, bookworm.pin_reason),
                         ("3.2.3-bookworm", "up to date", "frozen"))
        self.assertIsNone(trixie.pin_reason)

    def test_source_links_the_commit_docker_makefile_builds(self):
        spec = {"name": "agglayer-dashboard", "source": "agglayer-dashboard"}
        component = self.extractor._extra_image("AGGLAYER_DASHBOARD_IMAGE", "ghcr.io/o/dashboard:v4fixed", spec)
        self.assertRegex(component.version_source_url,
                         r"^https://github\.com/xavier-romero/agglayer-dashboard/commit/[0-9a-f]{40}$")
        self.assertIsNone(component.status)

if __name__ == "__main__":
    unittest.main()
