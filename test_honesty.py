from honesty import find_unsupported

ORIGINAL = (
    "Built 12 endpoints in PostgreSQL and Flask. "
    "Cut latency from 420 ms to 180 ms. Handled 40,000 transactions."
)


def test_facts_from_the_resume_are_not_flagged():
    # PostgreSQL is a SQL database, so saying "SQL" is fair
    assert find_unsupported(ORIGINAL, "Built 12 endpoints using SQL and Flask") == []


def test_new_numbers_and_tools_are_flagged():
    new = "Cut latency by 57% with Redis and Docker"
    assert find_unsupported(ORIGINAL, new) == ["number: 57%", "term: redis", "term: docker"]


def test_same_number_written_differently_is_not_flagged():
    assert find_unsupported(ORIGINAL, "Processed 40K transactions, up 12%") == ["number: 12%"]


def test_placeholders_are_allowed():
    assert find_unsupported(ORIGINAL, "Cut latency by [57%] for [N users]") == []
