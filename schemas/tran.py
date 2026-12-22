from pydantic import BaseModel, Field
from typing import Optional, List
from datetime import datetime
from decimal import Decimal

class WalletTransferRequest(BaseModel):
    from_user_id: int = Field(..., description="The ID of the sender")
    to_user_id: int = Field(..., description="The ID of the recipient")
    amount: float = Field(..., gt=0, description="Amount to transfer")
    narration: Optional[str] = Field(None, description="Optional description for the transfer")
    tag: Optional[str] = Field(None, description="Optional expense/trail tag e.g. LIVE RECORDING")
    tax_type: Optional[str] = Field(None, description="Optional tax type e.g. wht, vat")
    tax_rate: Optional[float] = Field(None, ge=0, le=100, description="Optional tax rate percentage")

class GenerateVirtualAccountRequest(BaseModel):
    wallet_id: int = Field(..., description="The ID of the wallet to generate an account for")

class VirtualAccountResponseDetails(BaseModel):
    account_name: Optional[str] = None
    account_number: Optional[str] = None
    bank_name: Optional[str] = None

    class Config:
        orm_mode = True

class TransactionModel(BaseModel):
    id: int
    from_user_id: Optional[int] = None
    to_user_id: Optional[int] = None
    from_wallet_id: Optional[int] = None
    to_wallet_id: Optional[int] = None
    invoice_id: Optional[int] = None
    bank_account_id: Optional[int] = None
    project_id: Optional[int] = None
    tag: Optional[str] = None
    tax_type: Optional[str] = None
    tax_rate: Optional[Decimal] = None
    tax_amount: Optional[Decimal] = None
    net_amount: Optional[Decimal] = None
    provider: Optional[str] = None
    transaction_type: Optional[str] = None
    reference: Optional[str] = None
    external_reference: Optional[str] = None
    amount: Optional[Decimal] = None
    fee: Optional[Decimal] = None
    total_amount: Optional[Decimal] = None
    narration: Optional[str] = None
    external_account_name: Optional[str] = None
    external_account_number: Optional[str] = None
    external_bank_name: Optional[str] = None
    from_wallet_previous_balance: Optional[Decimal] = None
    from_wallet_new_balance: Optional[Decimal] = None
    to_wallet_previous_balance: Optional[Decimal] = None
    to_wallet_new_balance: Optional[Decimal] = None
    status: Optional[int] = None
    # meta_data: Optional[dict] = None
    created_at: Optional[datetime] = None

    class Config:
        orm_mode = True

class TransactionResponseModel(BaseModel):
    status: bool
    message: str
    data: Optional[TransactionModel] = None

    class Config:
        orm_mode = True


class WithdrawalResponse(BaseModel):
    status: bool
    message: str
    data: Optional[TransactionModel] = None

    class Config:
        orm_mode = True

class GenerateVirtualAccountResponse(BaseModel):
    status: bool
    message: str
    data: Optional[VirtualAccountResponseDetails] = None

    class Config:
        orm_mode = True

class ProjectWalletTransferRequest(BaseModel):
    project_id: int = Field(..., description="The ID of the project wallet")
    amount: float = Field(..., gt=0, description="Amount to transfer")
    narration: Optional[str] = Field(None, description="Optional description for the transfer")
    tag: Optional[str] = Field(None, description="Optional expense/trail tag")

class BulkWalletTransferItem(BaseModel):
    to_user_id: int = Field(..., description="The ID of the recipient")
    amount: float = Field(..., gt=0, description="Amount to transfer")
    narration: Optional[str] = Field(None, description="Optional description for the transfer")
    tag: Optional[str] = Field(None, description="Optional expense/trail tag")
    tax_type: Optional[str] = Field(None, description="Optional tax type e.g. wht, vat")
    tax_rate: Optional[float] = Field(None, ge=0, le=100, description="Optional tax rate percentage")

class GuestTransferItem(BaseModel):
    claim_id: int = Field(..., description="ID of a ready guest payout claim")
    amount: float = Field(..., gt=0, description="Amount to pay out")
    narration: Optional[str] = Field(None, description="Optional description")
    tag: Optional[str] = Field(None, description="Optional expense/trail tag")
    tax_type: Optional[str] = Field(None, description="Optional tax type e.g. wht, vat")
    tax_rate: Optional[float] = Field(None, ge=0, le=100, description="Optional tax rate percentage")

class BulkWalletTransferRequest(BaseModel):
    from_user_id: int = Field(..., description="The ID of the sender for all transfers")
    transfers: List[BulkWalletTransferItem] = Field(..., min_length=1, description="List of individual transfers")
    tag: Optional[str] = Field(None, description="Optional shared tag applied to transfers without an item tag")

class BulkProjectWalletTransferRequest(BaseModel):
    project_id: int = Field(..., description="The ID of the project for all transfers")
    transfers: List[BulkWalletTransferItem] = Field(default_factory=list, description="List of internal wallet transfers")
    guest_transfers: List[GuestTransferItem] = Field(default_factory=list, description="Optional list of guest bank payouts")
    tag: Optional[str] = Field(None, description="Optional shared tag applied to transfers without an item tag")

class BankAccountModel(BaseModel):
    id: int
    user_id: int
    account_name: str
    account_number: str
    bank_name: str
    bank_code: str
    is_default: bool
    status: int
    created_at: Optional[datetime] = None

    class Config:
        orm_mode = True

class KoraBankItem(BaseModel):
    name: Optional[str] = None
    slug: Optional[str] = None
    code: Optional[str] = None
    country: Optional[str] = None
    nibss_bank_code: Optional[str] = None

    class Config:
        orm_mode = True

class KoraBankListResponse(BaseModel):
    status: bool
    message: str
    data: List[KoraBankItem]

    class Config:
        orm_mode = True

class KoraResolveAccountData(BaseModel):
    account_number: Optional[str] = None
    account_name: Optional[str] = None
    bank_code: Optional[str] = None
    bank_name: Optional[str] = None

class KoraResolveAccountResponse(BaseModel):
    status: bool
    message: str
    data: Optional[KoraResolveAccountData] = None

    class Config:
        orm_mode = True

class WithdrawalRequest(BaseModel):
    bank_account_id: int = Field(..., description="The ID of the saved bank account to transfer to")
    amount: float = Field(..., gt=0, description="Amount to transfer")
    narration: Optional[str] = Field(None, description="Optional description for the transfer")
    tag: Optional[str] = Field(None, description="Optional expense/trail tag")
    tax_type: Optional[str] = Field(None, description="Optional tax type e.g. wht, vat")
    tax_rate: Optional[float] = Field(None, ge=0, le=100, description="Optional tax rate percentage")

    class Config:
        orm_mode = True

class ResolveBankAccountRequest(BaseModel):
    bank_code: str = Field(..., description="The bank code")
    account_number: str = Field(..., description="The bank account number")

    class Config:
        orm_mode = True

class CreateBankAccountRequest(BaseModel):
    account_name: str
    account_number: str
    bank_name: str
    bank_code: str
    is_default: bool = False

    class Config:
        orm_mode = True

class UpdateBankAccountRequest(BaseModel):
    account_name: Optional[str] = None
    account_number: Optional[str] = None
    bank_name: Optional[str] = None
    bank_code: Optional[str] = None
    is_default: Optional[bool] = None

    class Config:
        orm_mode = True

class BankAccountResponseModel(BaseModel):
    status: bool
    message: str
    data: Optional[BankAccountModel] = None

    class Config:
        orm_mode = True