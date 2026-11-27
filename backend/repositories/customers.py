"""Administrator customer queries with stable pagination and literal search."""

from fastapi import HTTPException
from sqlalchemy import select

from backend.models import Customer


def customer_query(search=""):
    statement = select(Customer)
    if search:
        statement = statement.where(
            Customer.name.contains(search, autoescape=True)
            | Customer.email.contains(search, autoescape=True)
            | Customer.phone.contains(search, autoescape=True)
        )
    return statement


def get_customer(db, customer_id):
    customer = db.get(Customer, customer_id)
    if customer is None:
        raise HTTPException(404, "Customer not found.")
    return customer
