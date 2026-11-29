from pydantic import BaseModel, Field


class ExcelRowError(BaseModel):
    row_number: int
    message: str


class ExcelImportResponse(BaseModel):
    kind: str
    dry_run: bool
    total_rows: int
    valid_count: int
    error_count: int
    imported_count: int
    errors: list[ExcelRowError] = Field(default_factory=list)

