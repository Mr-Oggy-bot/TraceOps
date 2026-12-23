"""Completed evaluation reads only; single existing local-user session scope."""
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from sqlalchemy import text
from app import auth
from app.db import engine

router=APIRouter(prefix='/api/v1/evaluations')

@router.get('')
def listing(limit: int=Query(default=20,ge=1,le=50),user=Depends(auth.authenticate)):
    with auth.evaluation_read(user) as connection:
        rows=connection.execute(text("SELECT id,created_at,payload->'manifest' AS manifest FROM evaluation_runs ORDER BY created_at DESC,id LIMIT :limit"),{'limit':limit}).mappings().all()
    return {'items':[dict(row) for row in rows]}

@router.get('/{identity}')
def get(identity: UUID,user=Depends(auth.authenticate)):
    with auth.evaluation_read(user) as connection:
        payload=connection.execute(text('SELECT payload FROM evaluation_runs WHERE id=:id'),{'id':identity}).scalar()
    if payload is None:raise HTTPException(404,'evaluation_not_found')
    return payload
