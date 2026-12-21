"""Customer-ownership helpers shared by the Account and Transaction services."""

from sqlmodel import Session, select

from banking_shared.models import Product


def require_identifier(value: str, field_name: str) -> None:
    if not value or not value.strip():
        raise ValueError(f"{field_name} is empty or null")


def get_owned_product(
    session: Session,
    product_id: str,
    customer_id: str,
    product_types: tuple[str, ...] | None = None,
) -> Product:
    require_identifier(product_id, "AccountId")
    statement = (
        select(Product)
        .where(Product.product_number == product_id)
        .where(Product.customer_id == customer_id)
    )
    if product_types is not None:
        statement = statement.where(Product.product_type.in_(product_types))
    products = session.exec(statement.limit(2)).all()
    if len(products) != 1:
        raise PermissionError("Account does not belong to the authenticated customer")
    return products[0]
