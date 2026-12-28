"""The README visuals stay plain, small and present."""
import os
import sys
sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import own_git  # noqa: E402,F401

import re
import unittest
import xml.etree.ElementTree as ET
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
IMAGES = sorted((ROOT / "docs" / "images").glob("*.svg"))
SIZE_CAP = 15 * 1024
EXPECTED = {"logo.svg", "cover.svg", "how-it-works.svg", "install.svg", "reviewer.svg", "focus-doctor.svg"}


DENY_TAGS = {"script", "foreignobject", "image", "iframe"}


def svg_problems(data):
    """Return the reasons an SVG is not plain, small and self-contained."""
    problems = []
    if len(data) >= SIZE_CAP:
        problems.append("too large")
    root = ET.fromstring(data)  # raises if it does not parse as XML
    if root.tag.split("}")[-1] != "svg":
        problems.append("root is not svg")
    text = data.decode("utf-8")
    for pattern, why in ((r"(?i)\bon[a-z]+\s*=", "event attribute"),
                         (r"(?i)url\(\s*['\"]?(?!#)", "non-local url()"),
                         (r"(?i)@import", "@import"),
                         (r"(?i)(https?:)?//(?!www\.w3\.org/2000/svg)[a-z0-9.-]+\.[a-z]{2,}", "external URL")):
        if re.search(pattern, text):
            problems.append(why)
    for el in root.iter():
        if not isinstance(el.tag, str):
            continue
        name = el.tag.split("}")[-1].lower()  # local name, whatever the namespace prefix
        if name in DENY_TAGS:
            problems.append("element " + name)
        for key, value in el.attrib.items():
            if key.split("}")[-1].lower() == "href" and not value.startswith("#"):
                problems.append("external href %r" % value)
    return problems


class SvgTests(unittest.TestCase):
    def test_expected_images_exist(self):
        self.assertTrue(EXPECTED <= {p.name for p in IMAGES})

    def test_each_svg_is_plain_and_small(self):
        for path in IMAGES:
            with self.subTest(image=path.name):
                self.assertEqual(svg_problems(path.read_bytes()), [])

    def test_prefixed_unsafe_elements_are_rejected(self):
        ns = 'xmlns:s="http://www.w3.org/2000/svg"'
        for tag in ("script", "image", "foreignObject", "iframe"):
            with self.subTest(tag=tag):
                data = ("<s:svg %s><s:%s>x</s:%s></s:svg>" % (ns, tag, tag)).encode()
                self.assertTrue(svg_problems(data), tag)
        plain = ("<svg xmlns='http://www.w3.org/2000/svg'><script>x</script></svg>").encode()
        self.assertTrue(svg_problems(plain))
        clean = ("<s:svg %s><s:rect width='1' height='1'/></s:svg>" % ns).encode()
        self.assertEqual(svg_problems(clean), [])


class ReadmeTests(unittest.TestCase):
    def test_images_named_in_the_readme_exist(self):
        text = (ROOT / "README.md").read_text(encoding="utf-8")
        local = [m for m in re.findall(r'src="([^"]+)"', text) + re.findall(r"!\[[^\]]*\]\(([^)\s]+)\)", text)
                 if not m.startswith(("http://", "https://"))]
        self.assertTrue(local)
        for rel in local:
            with self.subTest(image=rel):
                self.assertTrue((ROOT / rel).is_file())

    def test_every_svg_is_used_in_the_readme_or_the_reference_page(self):
        readme, reference = ((ROOT / rel).read_text(encoding="utf-8") for rel in ("README.md", "docs/reference.md"))
        for path in IMAGES:
            with self.subTest(image=path.name):
                self.assertTrue('src="docs/images/%s"' % path.name in readme or 'src="images/%s"' % path.name in reference)


if __name__ == "__main__":
    unittest.main()
