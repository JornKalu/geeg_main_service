from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.orm import Session

from database.db import get_db
from modules.projects.lifecycle import (
    get_public_claim_preview,
    get_public_invite_preview,
    submit_guest_bank_details,
)
from schemas.proj import SubmitGuestBankDetailsModel

router = APIRouter(
    prefix="/public",
    tags=["Public Links"],
)


@router.get("/invites/{token}")
def preview_invite(token: str, db: Session = Depends(get_db)):
    result = get_public_invite_preview(db=db, token=token)
    if not result.get("status"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=result.get("message"))
    return result


@router.get("/claims/{token}")
def preview_guest_claim(token: str, db: Session = Depends(get_db)):
    result = get_public_claim_preview(db=db, token=token)
    if not result.get("status"):
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=result.get("message"))
    return result


@router.post("/claims/{token}/bank-details")
def submit_claim_bank_details(token: str, fields: SubmitGuestBankDetailsModel, db: Session = Depends(get_db)):
    result = submit_guest_bank_details(
        db=db,
        token=token,
        bank_code=fields.bank_code,
        bank_name=fields.bank_name,
        account_number=fields.account_number,
        guest_name=fields.guest_name,
        guest_email=fields.guest_email,
        guest_phone=fields.guest_phone,
    )
    if not result.get("status"):
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail=result.get("message"))
    return {
        "status": True,
        "message": result.get("message"),
        "data": {
            "claim_token": result["data"].claim_token,
            "bank_name": result["data"].bank_name,
            "account_number": result["data"].account_number,
            "account_name": result["data"].account_name,
            "status": result["data"].status,
        },
    }
