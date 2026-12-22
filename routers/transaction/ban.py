from fastapi import APIRouter, Depends, HTTPException, status, Query, Request
from fastapi.responses import JSONResponse
from sqlalchemy.orm import Session
from database.db import get_db
from modules.transactions.bank import insert_new_bank_account, update_existing_bank_account, delete_existing_bank_account, retrieve_bank_accounts, retrieve_single_bank_account, make_bank_account_default, process_external_bank_transfer
from modules.external.korapay import get_bank_list, resolve_bank_account
from database.schema import CreateBankAccountRequest, UpdateBankAccountRequest, BankAccountModel, BankAccountResponseModel, ErrorResponse, PlainResponse, ResolveBankAccountRequest, PlainResponseData, KoraBankListResponse, KoraResolveAccountResponse, WithdrawalRequest, WithdrawalResponse
from modules.authentication.auth import auth
from fastapi_pagination import Page

router = APIRouter(
    prefix="/bank-accounts",
    tags=["Bank Accounts"]
)


@router.get("/external_banks", response_model=KoraBankListResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def list_banks(request: Request, user=Depends(auth.auth_wrapper)):
    """
    Retrieve a list of supported banks for payouts from KoraPay.
    """
    result = get_bank_list()
    if not result.get('status') or result.get('status_code', 500) >= 400 or not isinstance(result.get('data'), dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result.get('message') or 'Failed to retrieve banks')
    return result.get('data')

@router.post("/external_banks/resolve", response_model=KoraResolveAccountResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def resolve_account(request: Request, fields: ResolveBankAccountRequest, user=Depends(auth.auth_wrapper)):
    """
    Verify bank account details using KoraPay.
    """
    result = resolve_bank_account(bank_code=fields.bank_code, account_number=fields.account_number)
    if not result.get('status') or result.get('status_code', 500) >= 400 or not isinstance(result.get('data'), dict):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result.get('message') or 'Failed to resolve bank account')
    return result.get('data')

@router.post("/create", response_model=BankAccountResponseModel, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def create(request: Request, fields: CreateBankAccountRequest, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    return insert_new_bank_account(
        db=db, 
        user_id=user['id'], 
        account_name=fields.account_name, 
        account_number=fields.account_number, 
        bank_name=fields.bank_name, 
        bank_code=fields.bank_code, 
        is_default=fields.is_default
    )

@router.post("/update/{id}", response_model=PlainResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def update(request: Request, id: int, fields: UpdateBankAccountRequest, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    values = fields.model_dump()
    result = update_existing_bank_account(db=db, id=id, user_id=user['id'], values=values)
    if not result.get('status'):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result.get('message'))
    return result

@router.get("/delete/{id}", response_model=PlainResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def delete(request: Request, id: int, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    result = delete_existing_bank_account(db=db, id=id, user_id=user['id'])
    if not result.get('status'):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result.get('message'))
    return result

@router.get("/", response_model=Page[BankAccountModel], responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def get_all(request: Request, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db), bank_name: str = Query(None), bank_code: str = Query(None)):
    filters = {}
    if bank_name:
        filters['bank_name'] = bank_name
    if bank_code:
        filters['bank_code'] = bank_code
    return retrieve_bank_accounts(db=db, user_id=user['id'], filters=filters)

@router.get("/get_single/{id}", response_model=BankAccountResponseModel, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def get_single(request: Request, id: int, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    result = retrieve_single_bank_account(db=db, id=id, user_id=user['id'])
    if not result.get('status'):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result.get('message'))
    return result

@router.get("/set-default/{id}", response_model=PlainResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def set_default(request: Request, id: int, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    result = make_bank_account_default(db=db, id=id, user_id=user['id'])
    if not result.get('status'):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result.get('message'))
    return result

@router.post("/external_banks/withdraw", response_model=WithdrawalResponse, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def withdraw_funds(request: Request, fields: WithdrawalRequest, user=Depends(auth.auth_wrapper), db: Session = Depends(get_db)):
    """
    Initiate a withdrawal from user wallet to an external bank account.
    """
    result = process_external_bank_transfer(
        db=db,
        user_id=user['id'],
        user_email=user['email'],
        bank_account_id=fields.bank_account_id,
        amount=fields.amount,
        narration=fields.narration,
        tag=fields.tag,
        tax_type=fields.tax_type,
        tax_rate=fields.tax_rate,
    )
    if not result.get('status'):
        # raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result.get('message'))
        return JSONResponse(
            status_code=status.HTTP_400_BAD_REQUEST, 
            content=result
        )
    return result
