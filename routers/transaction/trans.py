from typing import List, Dict
from fastapi import APIRouter, Request, Depends, HTTPException, Query
from fastapi.responses import Response
from modules.authentication.auth import auth
from modules.transactions.core import retrieve_transactions, retrieve_single_transaction
from modules.transactions.reporting import (
    export_transactions_csv,
    get_owner_project_wallet_ids,
    get_tax_summary,
    get_transactions_summary,
    get_user_tags,
)
from modules.utils.tools import process_date_string
from database.schema import ErrorResponse, PlainResponse, TransactionModel, TransactionResponseModel
from database.db import get_db
from sqlalchemy.orm import Session
from fastapi_pagination import LimitOffsetPage, Page

router = APIRouter(
    prefix="/transactions",
    tags=["transactions"]
)


def _build_filters(db: Session, user_id: int, transaction_type=None, wallet_id=None, status=None, bank_account_id=None, invoice_id=None, project_id=None, tag=None, search=None, from_date=None, to_date=None):
    filters = {
        'user_id': user_id,
        'owner_project_wallet_ids': get_owner_project_wallet_ids(db, user_id),
    }
    if transaction_type:
        filters['transaction_type'] = transaction_type
    if bank_account_id is not None:
        filters['bank_account_id'] = bank_account_id
    if invoice_id is not None:
        filters['invoice_id'] = invoice_id
    if wallet_id is not None:
        filters['wallet_id'] = wallet_id
    if status is not None:
        filters['status'] = status
    if project_id is not None:
        filters['project_id'] = project_id
    if tag:
        filters['tag'] = tag
    if search:
        filters['search'] = search
    if from_date:
        parsed_from = process_date_string(from_date)
        if parsed_from:
            filters['from_date'] = parsed_from
    if to_date:
        parsed_to = process_date_string(to_date)
        if parsed_to:
            filters['to_date'] = parsed_to
    return filters


@router.get("/", response_model=Page[TransactionModel], responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def get_all(
    request: Request,
    db: Session = Depends(get_db),
    user=Depends(auth.auth_wrapper),
    transaction_type: str = Query(None),
    wallet_id: str = Query(None),
    status: int = Query(None),
    bank_account_id: int = Query(None),
    invoice_id: int = Query(None),
    project_id: int = Query(None),
    tag: str = Query(None),
    search: str = Query(None),
    from_date: str = Query(None),
    to_date: str = Query(None),
):
    filters = _build_filters(db, user['id'], transaction_type, wallet_id, status, bank_account_id, invoice_id, project_id, tag, search, from_date, to_date)
    return retrieve_transactions(db=db, filters=filters)


@router.get("/tags")
def list_tags(db: Session = Depends(get_db), user=Depends(auth.auth_wrapper)):
    return {"status": True, "message": "Success", "data": get_user_tags(db, user['id'])}


@router.get("/summary")
def summary(
    db: Session = Depends(get_db),
    user=Depends(auth.auth_wrapper),
    transaction_type: str = Query(None),
    wallet_id: str = Query(None),
    status: int = Query(None),
    project_id: int = Query(None),
    tag: str = Query(None),
    search: str = Query(None),
    from_date: str = Query(None),
    to_date: str = Query(None),
):
    filters = _build_filters(db, user['id'], transaction_type, wallet_id, status, None, None, project_id, tag, search, from_date, to_date)
    return {"status": True, "message": "Success", "data": get_transactions_summary(db, user['id'], filters)}


@router.get("/export")
def export(
    db: Session = Depends(get_db),
    user=Depends(auth.auth_wrapper),
    transaction_type: str = Query(None),
    wallet_id: str = Query(None),
    status: int = Query(None),
    project_id: int = Query(None),
    tag: str = Query(None),
    search: str = Query(None),
    from_date: str = Query(None),
    to_date: str = Query(None),
):
    filters = _build_filters(db, user['id'], transaction_type, wallet_id, status, None, None, project_id, tag, search, from_date, to_date)
    csv_data = export_transactions_csv(db, user['id'], filters)
    filename = f"geeg_transactions_{tag or 'all'}.csv".replace(" ", "_")
    return Response(
        content=csv_data,
        media_type="text/csv",
        headers={"Content-Disposition": f'attachment; filename="{filename}"'},
    )


@router.get("/tax-summary")
def tax_summary(
    db: Session = Depends(get_db),
    user=Depends(auth.auth_wrapper),
    from_date: str = Query(None),
    to_date: str = Query(None),
):
    parsed_from = process_date_string(from_date) if from_date else None
    parsed_to = process_date_string(to_date) if to_date else None
    return {"status": True, "message": "Success", "data": get_tax_summary(db, user['id'], parsed_from, parsed_to)}


@router.get("/get_single/{transaction_id}", response_model=TransactionResponseModel, responses={404: {"model": ErrorResponse}, 401: {"model": ErrorResponse}, 403: {"model": ErrorResponse}})
def get_single(request: Request, db: Session = Depends(get_db), user=Depends(auth.auth_wrapper), transaction_id: int = 0):
    return retrieve_single_transaction(db=db, id=transaction_id, user_id=user['id'])
