from app.domain.reading import assess_question


def test_third_option_is_c_when_the_full_option_set_is_detected():
    result = assess_question(
        expected_number=11,
        detected_number=11,
        expected_option_count=4,
        option_confidences=[0.91, 0.88, 0.94, 0.90],
        marked_positions=[3],
        link_confidence=0.92,
    )
    assert result["candidate"] == "C"
    assert result["status"] == "automatic"


def test_missing_question_never_shifts_answers_to_following_numbers():
    result = assess_question(
        expected_number=12,
        detected_number=None,
        expected_option_count=4,
        option_confidences=[],
        marked_positions=[],
        link_confidence=0.0,
    )
    assert result["status"] == "link_review"
    assert result["candidate"] is None


def test_two_marked_options_always_require_human_review():
    result = assess_question(
        expected_number=13,
        detected_number=13,
        expected_option_count=4,
        option_confidences=[0.9, 0.9, 0.9, 0.9],
        marked_positions=[2, 4],
        link_confidence=0.99,
    )
    assert result["status"] == "answer_review"
    assert result["candidate"] is None


def test_confidence_at_84_percent_passes_the_new_experimental_threshold():
    result = assess_question(
        expected_number=14,
        detected_number=14,
        expected_option_count=4,
        option_confidences=[0.84, 0.91, 0.92, 0.90],
        marked_positions=[1],
        link_confidence=0.96,
    )
    assert result["candidate"] == "A"
    assert result["status"] == "automatic"


def test_confidence_below_70_percent_requires_review():
    result = assess_question(
        expected_number=14,
        detected_number=14,
        expected_option_count=4,
        option_confidences=[0.6999, 0.91, 0.92, 0.90],
        marked_positions=[1],
        link_confidence=0.96,
    )
    assert result["candidate"] == "A"
    assert result["status"] == "answer_review"
    assert result["reason"] == "A confiança está abaixo do limite experimental de 70%."


def test_confidence_at_70_percent_passes_inclusively():
    result = assess_question(
        expected_number=14,
        detected_number=14,
        expected_option_count=4,
        option_confidences=[0.70, 0.91, 0.92, 0.90],
        marked_positions=[1],
        link_confidence=0.96,
    )
    assert result["status"] == "automatic"


def test_incomplete_option_set_requires_review_without_shifting_answers():
    result = assess_question(
        expected_number=15,
        detected_number=15,
        expected_option_count=4,
        option_confidences=[0.91, 0.88, 0.94],
        marked_positions=[3],
        link_confidence=0.95,
    )
    assert result["status"] == "answer_review"
    assert result["candidate"] is None
