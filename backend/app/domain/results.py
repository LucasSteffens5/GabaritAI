def finalize_answers(answers: list[dict], questions: list[dict]) -> tuple[list[dict], int]:
    answers_by_number = {answer["expected_number"]: dict(answer) for answer in answers}
    finalized = []
    correct_count = 0

    for question in questions:
        number = question["printed_number"]
        correct_answer = question["correct_answer"]
        answer = answers_by_number.get(number, {"expected_number": number, "final_answer": None})
        answer["correct_answer"] = correct_answer
        answer["result"] = "correct" if answer.get("final_answer") == correct_answer else "incorrect"
        correct_count += answer["result"] == "correct"
        finalized.append(answer)

    return finalized, correct_count
