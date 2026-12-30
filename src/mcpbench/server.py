"""Synthetic order service exposed through the official MCP stdio transport."""
from mcp.server.fastmcp import FastMCP

mcp = FastMCP("mcpbench-orders")
ORDERS = {
    "A-104": {"order_id": "A-104", "status": "processing", "total": 42.50},
    "B-205": {"order_id": "B-205", "status": "shipped", "total": 18.00},
}


@mcp.tool()
def get_order(order_id: str) -> dict:
    """Look up an order by its exact identifier."""
    if order_id not in ORDERS:
        raise ValueError(f"Order {order_id} was not found")
    return dict(ORDERS[order_id])


@mcp.tool()
def cancel_order(order_id: str) -> dict:
    """Cancel an order that is currently processing."""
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
