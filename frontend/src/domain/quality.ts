export function canApprovePhoto(status: string): boolean {
  return status === 'recusado'
}

export function hasValidApprovalDetails(responsible: string, justification: string): boolean {
  return responsible.trim().length >= 2 && justification.trim().length >= 8
}
