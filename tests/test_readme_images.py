"""The README visuals stay plain, small and present."""
import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGES = sorted((ROOT / "docs" / "images").glob("*.svg"))
SIZE_CAP = 15 * 1024
EXPECTED = {"logo.svg", "cover.svg", "how-it-works.svg", "install.svg", "reviewer.svg"}


class SvgTests(unittest.TestCase):
    def test_expected_images_exist(self):
        self.assertTrue(EXPECTED <= {p.name for p in IMAGES})

    def test_each_svg_is_plain_and_small(self):
        for path in IMAGES:
            with self.subTest(image=path.name):
                data = path.read_bytes()
                self.assertLess(len(data), SIZE_CAP)
                root = ET.fromstring(data)  # parses as XML
                self.assertTrue(root.tag.endswith("}svg") or root.tag == "svg")
                text = data.decode("utf-8")
                self.assertNotRegex(text, r"(?i)<script")
                self.assertNotRegex(text, r"(?i)\bon[a-z]+\s*=")
                self.assertNotRegex(text, r"(?i)<(foreignobject|image|iframe)\b")
                self.assertNotRegex(text, r"(?i)url\(\s*['\"]?(?!#)")  # only url(#local) allowed
                self.assertNotRegex(text, r"(?i)@import")
                for el in root.iter():
                    for key, value in el.attrib.items():
                        if key.split("}")[-1] == "href":
                            self.assertTrue(value.startswith("#"), "%s: external href %r" % (path.name, value))
                self.assertNotRegex(text, r"(?i)(https?:)?//(?!www\.w3\.org/2000/svg)[a-z0-9.-]+\.[a-z]{2,}")


class ReadmeTests(unittest.TestCase):
    def test_images_named_in_the_readme_exist(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        local = [m for m in re.findall(r'src="([^"]+)"', text) + re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", text)
                 if not m.startswith(("http://", "https://"))]
        self.assertTrue(local)
        for rel in local:
            with self.subTest(image=rel):
                self.assertTrue((ROOT / rel).is_file())

    def test_every_svg_is_used_in_the_readme(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        for path in IMAGES:
            self.assertIn("docs/images/" + path.name, text)


if __name__ == "__main__":
    unittest.main()
