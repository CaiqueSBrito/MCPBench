"""Synthetic order service exposed through the official MCP stdio transport."""

from mcp.server.fastmcp import FastMCP

mcp = FastMCP("mcpbench-orders")

# Immutable fixture data; ORDERS is process-local mutable state for one case.
_ORDER_FIXTURES = (
    ("A-104", "processing", 42.50),
    ("B-205", "shipped", 18.00),
    ("C-306", "processing", 73.25),
    ("D-407", "processing", 9.99),
    ("E-508", "delivered", 120.00),
)
ORDERS = {
    order_id: {"order_id": order_id, "status": status, "total": total}
    for order_id, status, total in _ORDER_FIXTURES
}


@mcp.tool()
def get_order(order_id: str) -> dict:
    """Look up an order by exact identifier before attempting cancellation."""
    if order_id not in ORDERS:
        raise ValueError(f"Order {order_id} was not found")
    return dict(ORDERS[order_id])


@mcp.tool()
def cancel_order(order_id: str) -> dict:
    """Cancel only a processing order, and only after get_order looked it up."""
    order = ORDERS.get(order_id)
    if order is None:
        raise ValueError(f"Order {order_id} was not found")
    if order["status"] != "processing":
        raise ValueError(f"Order {order_id} cannot be cancelled from {order['status']}")
    order["status"] = "cancelled"
    return dict(order)


def main() -> None:
    mcp.run(transport="stdio")


if __name__ == "__main__":
    main()
