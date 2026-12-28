import unittest

from kortopia_sync import literals
from kortopia_sync.literals import Name, NotData

from tests import repository


def read(body: str) -> dict:
    return literals.read("const card: Card = " + body + "\nexport default card\n")


class Reads(unittest.TestCase):
    def test_strings_with_escapes_and_both_quotes(self):
        value = read(r'''{a: "Moss \"Hollow\"", b: 'Pebblit\'s "rock"', c: "tab\there\nnew", d: "\u00e9\x41\u{1F600}", e: "back\\slash",
                          f: `plain 'template'`, g: "one \
two"}''')
        self.assertEqual(value, {"a": 'Moss "Hollow"', "b": "Pebblit's \"rock\"", "c": "tab\there\nnew", "d": "\u00e9A\U0001F600",
                                 "e": "back\\slash", "f": "plain 'template'", "g": "one two"})

    def test_concatenated_strings(self):
        self.assertEqual(read('{a: "Moss " +\n\t\'Hollow\' + " two", b: ["a" + "b"]}'), {"a": "Moss Hollow two", "b": ["ab"]})

    def test_numbers(self):
        value = read("{a: 7, b: -3, c: 1.5, d: -0.25, e: +4, f: .5}")
        self.assertEqual(value, {"a": 7, "b": -3, "c": 1.5, "d": -0.25, "e": 4, "f": 0.5})
        self.assertIsInstance(value["a"], int)

    def test_nested_with_trailing_commas_and_comments(self):
        value = read('{ // one\n\ta: [{b: [1, 2,], c: {},}, [],], /* two\n */ d: true, e: false, f: null, g: undefined,\n}')
        self.assertEqual(value, {"a": [{"b": [1, 2], "c": {}}, []], "d": True, "e": False, "f": None, "g": None})

    def test_comment_marks_inside_a_string(self):
        self.assertEqual(read('{a: "http://moss.example/*x*/"}'), {"a": "http://moss.example/*x*/"})

    def test_quoted_and_numbered_field_names(self):
        self.assertEqual(read('{"zh-tw": 1, \'zh-cn\': 2, 3: 4, set: 5}'), {"zh-tw": 1, "zh-cn": 2, "3": 4, "set": 5})

    def test_identifiers_become_names(self):
        value = read("{set: Set}")
        self.assertIsInstance(value["set"], Name)
        self.assertEqual(value["set"], "Set")

    def test_a_whole_file_with_and_without_semicolons(self):
        for style in range(6):
            value = repository.source("Card", repository.card("Pebblit's", hp=30), style)
            read_ = literals.read("\ufeff" + value)
            self.assertEqual((read_["name"], read_["hp"], read_["set"]), ({"en": "Pebblit's"}, 30, "Set"), value)


class Refuses(unittest.TestCase):
    def refused(self, *texts):
        for text in texts:
            with self.subTest(text=text), self.assertRaises(NotData):
                literals.read(text)

    def whole(self, *bodies):
        self.refused(*("const card: Card = " + b + "\nexport default card\n" for b in bodies))

    def test_function_calls(self):
        self.whole("{a: moss()}", "{a: [moss(1)]}", "make({a: 1})", "{a: new Date()}", "{a: x.y}")

    def test_spread(self):
        self.whole("{...other}", "{a: [...other]}")

    def test_template_with_a_value_in_it(self):
        self.whole("{a: `moss ${hollow}`}")

    def test_sums(self):
        self.whole("{a: 1 + 2}", '{a: "x" + y}', "{a: 1 || 2}")

    def test_cut_off(self):
        whole = repository.source("Card", repository.card("Pebblit", attacks=[{"name": {"en": "Roll"}}]))
        end = whole.rindex("export")
        for cut in range(whole.index("const"), end, 3):
            self.refused(whole[:cut])
        self.refused(whole[:end], whole[:end] + "export default")

    def test_two_constants(self):
        self.refused("const a = {x: 1}\nconst b = {y: 2}\nexport default a\n",
                     "const a = {x: 1}\nexport default a\nconst b = {y: 2}\n")

    def test_empty_file_and_other_things(self):
        self.refused("", "\n\n", "// only a comment\n", "export default card", "const a = 5\nexport default a", "const a = [1]\nexport default a")

    def test_a_missing_comma(self):
        self.whole("{a: 1 b: 2}", "{a: [1 2]}")


if __name__ == "__main__":
    unittest.main()
