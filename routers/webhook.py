import json
from fastapi import APIRouter, Request, Depends, HTTPException, status
from sqlalchemy.orm import Session
from starlette.concurrency import run_in_threadpool
from database.db import get_session
from modules.transactions.hook import verify_korapay_signature, process_korapay_event

router = APIRouter(
    prefix="/webhook",
    tags=["Webhook"]
)

@router.post("/korapay")
async def korapay_webhook(request: Request, db: Session = Depends(get_session)):
    body = await request.body()
    headers = request.headers

    if not verify_korapay_signature(body, headers):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid signature")

    try:
        payload = json.loads(body)
    except ValueError:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid JSON payload")

    result = await run_in_threadpool(process_korapay_event, db, payload)
    if result.get("status") == "error":
        raise HTTPException(
            status_code=status.HTTP_500_INTERNAL_SERVER_ERROR,
            detail=result.get("message", "Webhook processing failed")
        )
    return result