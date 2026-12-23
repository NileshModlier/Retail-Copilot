class ToolRejection(Exception):
    def __init__(self, status: str, error_code: str, message: str, refusal_code: str | None = None):
        super().__init__(message)
        self.status = status
        self.error_code = error_code
        self.message = message
        self.refusal_code = refusal_code
