def can_approve_photo(*, status: str, approval: dict | None) -> bool:
    return status == "recusado" and approval is None


def clean_approval_details(responsible: str, justification: str) -> tuple[str, str]:
    responsible = responsible.strip()
    justification = justification.strip()
    if len(responsible) < 2:
        raise ValueError("Informe um responsável com pelo menos 2 caracteres.")
    if len(justification) < 8:
        raise ValueError("Informe uma justificativa com pelo menos 8 caracteres.")
    return responsible, justification


def validate_image_version(*, current: int, requested: int) -> None:
    if current != requested:
        raise ValueError("A foto foi substituída. Atualize a revisão antes de decidir.")
