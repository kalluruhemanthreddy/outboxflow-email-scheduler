import unittest
from services.email_service import (
    is_valid_email,
    parse_recipients_from_csv,
    parse_recipients_from_text,
    render_template_vars,
)


class TestEmailService(unittest.TestCase):
    def test_valid_emails(self):
        self.assertTrue(is_valid_email("user@example.com"))
        self.assertTrue(is_valid_email("first.last+tag@sub.domain.co"))
        self.assertFalse(is_valid_email("invalid-email"))
        self.assertFalse(is_valid_email("@missing.com"))

    def test_template_rendering(self):
        out = render_template_vars(
            "Hi {{name}} from {{company}} ({{email}})",
            name="Alex",
            company="Acme",
            email="alex@acme.com",
        )
        self.assertEqual(out, "Hi Alex from Acme (alex@acme.com)")

    def test_csv_parsing_and_deduplication(self):
        csv_bytes = (
            b"email,name,company\n"
            b"alex@acme.com,Alex,Acme\n"
            b"ALEX@acme.com,Alex Dup,Acme\n"
            b"bad-email,Oops,None\n"
            b"priya@cloud.ai,Priya,Cloud\n"
        )
        recipients, invalid = parse_recipients_from_csv(csv_bytes)
        self.assertEqual(len(recipients), 2)
        self.assertEqual(recipients[0]["email"], "alex@acme.com")
        self.assertEqual(recipients[1]["company"], "Cloud")
        self.assertEqual(invalid, ["bad-email"])

    def test_text_parsing(self):
        raw = "a@test.com, Alice, Alpha\nb@test.com, Bob, Beta\nnotanemail"
        recipients, invalid = parse_recipients_from_text(raw)
        self.assertEqual(len(recipients), 2)
        self.assertEqual(recipients[1]["name"], "Bob")
        self.assertEqual(invalid, ["notanemail"])


if __name__ == "__main__":
    unittest.main()
