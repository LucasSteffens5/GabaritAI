def validate_unique_printed_numbers(numbers: list[int]) -> None:
    if len(numbers) != len(set(numbers)):
        raise ValueError("Os números impressos precisam ser únicos.")
