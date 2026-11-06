class RAGError(Exception):
    """A safe, typed failure; exception details must not include provider payloads."""

    def __init__(self, status, reason):
        self.status = status
        self.reason = reason
        super().__init__(reason)
