from typing import Dict
from sqlalchemy.orm import Session
from database.model import get_transactions, get_single_transaction_by_id
from models.wallets import get_single_wallet_by_id
from models.projects import get_just_single_project_by_id
from fastapi_pagination.ext.sqlalchemy import paginate

def retrieve_transactions(db: Session, filters: Dict = None):
	data = get_transactions(db=db, filters=filters or {})
	return paginate(data)

def retrieve_single_transaction(db: Session, id: int = 0, user_id: int = None):
	transaction = get_single_transaction_by_id(db=db, id=id)
	if transaction is None:
		return {
			'status': False,
			'message': 'Transaction not found',
			'data': None
		}

	if user_id is not None:
		is_owner = (
			transaction.from_user_id == user_id
			or transaction.to_user_id == user_id
		)
		if not is_owner:
			for wid in (transaction.from_wallet_id, transaction.to_wallet_id):
				if wid:
					w = get_single_wallet_by_id(db=db, id=wid)
					if w and w.project_id:
						proj = get_just_single_project_by_id(db=db, id=w.project_id)
						if proj and proj.created_by == user_id:
							is_owner = True
							break
		if not is_owner:
			return {
				'status': False,
				'message': 'Transaction not found',
				'data': None
			}

	return {
		'status': True,
		'message': 'Success',
		'data': transaction
	}
