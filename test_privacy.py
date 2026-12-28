import pytest

from privacy import redact_text


@pytest.mark.parametrize("text, expected", [
    (
        "KAVYA NAIR Kochi, Kerala | kavya@gmail.com | +91 98765 43210 | linkedin.com/in/kavya-nair",
        "KAVYA NAIR Kochi, Kerala | [EMAIL] | [PHONE] | [LINK]",
    ),
    ("Portfolio: kavya.dev | LinkedIn.com/in/Kavya", "Portfolio: [LINK] | [LINK]"),
    ("Phone: (0484) 123 4567", "Phone: [PHONE]"),
])
def test_contact_details_are_removed(text, expected):
    assert redact_text(text) == expected


@pytest.mark.parametrize("text", [
    "Intern, Jun 2025 - Sep 2025",
    "B.Tech 2022 - 2026 2019 - 2021",
    "Skills: Socket.io, Node.js, ASP.NET",
])
def test_dates_and_tool_names_are_kept(text):
    assert redact_text(text) == text
