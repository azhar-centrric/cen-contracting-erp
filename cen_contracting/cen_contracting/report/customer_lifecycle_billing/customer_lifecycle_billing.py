import frappe


_LINK_QUERY_TARGET_COLUMN = {
    "quotation": "so_quot.quotation",
    "sales_order": "si_item.sales_order",
    "invoice": "si.name",
}


def _lifecycle_link_query(target_field, txt, start, page_len, filters):
    """
    Shared Link field query for the report's Quotation/Sales Order/Invoice filters.

    Each of these filters is scoped by whichever of the other two the user already picked, e.g.
    picking a Sales Order narrows the Invoice dropdown to invoices actually raised against it -
    mirroring get_data()'s own invoice -> Sales Order -> Quotation join instead of filtering each
    doctype against the plain `customer` field. That matters because a Quotation's own
    `party_name` is not necessarily the customer this report lists it under - the Sales Order
    built from it can carry a different customer (changed after the quotation stage, or copied
    across accounts) - so filtering by `party_name = customer` would miss quotations the report
    itself shows for that customer.
    """
    filters = frappe.parse_json(filters) if isinstance(filters, str) else (filters or {})

    conditions = []
    values = {"txt": f"%{txt}%", "start": start, "page_len": page_len}
    if filters.get("customer"):
        conditions.append("si.customer = %(customer)s")
        values["customer"] = filters["customer"]
    if filters.get("sales_order") and target_field != "sales_order":
        conditions.append("si_item.sales_order = %(sales_order)s")
        values["sales_order"] = filters["sales_order"]
    if filters.get("quotation") and target_field != "quotation":
        conditions.append("FIND_IN_SET(%(quotation)s, REPLACE(so_quot.quotation, ', ', ',')) > 0")
        values["quotation"] = filters["quotation"]

    condition_sql = ("AND " + " AND ".join(conditions)) if conditions else ""
    target_column = _LINK_QUERY_TARGET_COLUMN[target_field]

    return frappe.db.sql(f"""
        SELECT DISTINCT {target_column}
        FROM `tabSales Invoice` si
        LEFT JOIN `tabSales Invoice Item` si_item ON si_item.parent = si.name
        LEFT JOIN (
            SELECT parent AS sales_order, GROUP_CONCAT(DISTINCT prevdoc_docname SEPARATOR ', ') AS quotation
            FROM `tabSales Order Item`
            WHERE prevdoc_docname IS NOT NULL AND prevdoc_docname != ''
            GROUP BY parent
        ) so_quot ON so_quot.sales_order = si_item.sales_order
        WHERE si.docstatus = 1 {condition_sql}
            AND {target_column} IS NOT NULL
            AND {target_column} LIKE %(txt)s
        LIMIT %(start)s, %(page_len)s
    """, values)


@frappe.whitelist()
def quotation_query(doctype, txt, searchfield, start, page_len, filters):
    return _lifecycle_link_query("quotation", txt, start, page_len, filters)


@frappe.whitelist()
def sales_order_query(doctype, txt, searchfield, start, page_len, filters):
    return _lifecycle_link_query("sales_order", txt, start, page_len, filters)


@frappe.whitelist()
def invoice_query(doctype, txt, searchfield, start, page_len, filters):
    return _lifecycle_link_query("invoice", txt, start, page_len, filters)


def execute(filters=None):
    columns = get_columns()
    raw_data = get_data(filters)
    data = format_data_for_wireframe(raw_data)
    
    return columns, data

def get_columns():
    return [
        {"fieldname": "customer", "label": "Customer", "fieldtype": "Link", "options": "Customer", "width": 150},
        {"fieldname": "quotation", "label": "Quotation", "fieldtype": "Link", "options": "Quotation", "width": 130},
        {"fieldname": "project", "label": "Project", "fieldtype": "Link", "options": "Project", "width": 130},
        {"fieldname": "sales_order", "label": "Sales Order", "fieldtype": "Link", "options": "Sales Order", "width": 130},
        {"fieldname": "invoice", "label": "Invoice", "fieldtype": "Link", "options": "Sales Invoice", "width": 130},
        {"fieldname": "amount", "label": "Amount", "fieldtype": "Currency", "width": 120},
        {"fieldname": "received_amount", "label": "Received", "fieldtype": "Currency", "width": 120},
        {"fieldname": "balance", "label": "Balance", "fieldtype": "Currency", "width": 120},
        {"fieldname": "so_amount", "label": "SO Total Amount", "fieldtype": "Currency", "width": 130},
        {"fieldname": "so_received", "label": "SO Total Received", "fieldtype": "Currency", "width": 130},
        {"fieldname": "so_balance", "label": "SO Total Balance", "fieldtype": "Currency", "width": 130},
        {"fieldname": "so_pending", "label": "SO Pending Amount", "fieldtype": "Currency", "width": 130}
    ]

def get_data(filters):
    conditions = get_conditions(filters)

    # Query linking Invoice -> Order -> Quotation.
    # The quotation is pulled from a pre-aggregated per-Sales-Order subquery rather than joining
    # `tabSales Order Item` directly. A direct join fans out one row per Sales Order Item, and
    # collapses back to one row per (invoice, order) only when every item on the order shares the
    # same source quotation - an order built from items against different quotations produced
    # extra duplicate rows, each carrying the invoice's full amount/received/balance again,
    # silently inflating every sum built on top of this data (including the report's total row).
    query = f"""
        SELECT
            si.customer,
            so_quot.quotation,
            si.project,
            si_item.sales_order,
            si.name AS invoice,
            si.grand_total AS amount,
            -- outstanding_amount is tracked against the rounded total, not grand_total, so the
            -- rounding adjustment between them (e.g. 49.35 -> 49.00) was showing up as "received"
            -- on invoices with no payment at all. Falls back to grand_total when rounding is
            -- disabled (rounded_total left as 0).
            (COALESCE(NULLIF(si.rounded_total, 0), si.grand_total) - si.outstanding_amount) AS received_amount,
            si.outstanding_amount AS balance,
            so.base_grand_total AS so_amount
        FROM
            `tabSales Invoice` si
        LEFT JOIN
            `tabSales Invoice Item` si_item ON si_item.parent = si.name
        LEFT JOIN
            `tabSales Order` so ON so.name = si_item.sales_order
        LEFT JOIN (
            SELECT parent AS sales_order, GROUP_CONCAT(DISTINCT prevdoc_docname SEPARATOR ', ') AS quotation
            FROM `tabSales Order Item`
            WHERE prevdoc_docname IS NOT NULL AND prevdoc_docname != ''
            GROUP BY parent
        ) so_quot ON so_quot.sales_order = si_item.sales_order
        WHERE
            si.docstatus = 1 {conditions}
        GROUP BY
            si.name, si.customer, si.project, si_item.sales_order, so_quot.quotation, so.base_grand_total
        ORDER BY
            si.customer, si_item.sales_order, si.posting_date ASC
    """

    return frappe.db.sql(query, filters, as_dict=1)

def get_conditions(filters):
    filters = filters or {}
    conditions = ""
    if filters.get("customer"):
        conditions += " AND si.customer = %(customer)s"
    if filters.get("quotation"):
        # quotation is now a GROUP_CONCAT of possibly several values for the same order.
        conditions += " AND FIND_IN_SET(%(quotation)s, REPLACE(so_quot.quotation, ', ', ',')) > 0"
    if filters.get("sales_order"):
        conditions += " AND si_item.sales_order = %(sales_order)s"
    if filters.get("invoice"):
        conditions += " AND si.name = %(invoice)s"
    return conditions

def format_data_for_wireframe(raw_data):
    # Pass 1: Calculate sums per Sales Order, and per Invoice.
    # Invoice totals are needed separately because one invoice can be linked to more than one
    # Sales Order (a consolidated invoice) - it then appears once per order it touches, each time
    # carrying its own full amount/received/balance, which must be counted only once overall.
    so_totals = {}
    invoice_totals = {}
    for row in raw_data:
        if row.invoice not in invoice_totals:
            invoice_totals[row.invoice] = {
                "amount": row.amount or 0,
                "received": row.received_amount or 0,
                "balance": row.balance or 0,
            }
        if row.sales_order:
            if row.sales_order not in so_totals:
                so_totals[row.sales_order] = {"amount": row.so_amount or 0, "received": 0, "balance": 0, "invoiced": 0}
            so_totals[row.sales_order]["received"] += (row.received_amount or 0)
            so_totals[row.sales_order]["balance"] += (row.balance or 0)
            so_totals[row.sales_order]["invoiced"] += (row.amount or 0)

    # Pass 2: Format for wireframe
    formatted_data = []
    last_sales_order = None
    
    for row in raw_data:
        # Always set the SO totals for every row, since blanking them out
        # causes Frappe to render '0.00' for Currency fields.
        if row.sales_order in so_totals:
            row.so_received = so_totals[row.sales_order]["received"]
            row.so_balance = so_totals[row.sales_order]["balance"]
            so_invoiced = so_totals[row.sales_order]["invoiced"]
        else:
            row.so_received = 0
            row.so_balance = 0
            so_invoiced = 0

        # so_balance only covers invoices that already exist (e.g. it goes to 0 once a 90% down
        # payment invoice is fully paid), not the portion of the order never invoiced in the
        # first place. so_pending is what is still left to invoice on the order as a whole - it
        # drops to 10% as soon as that 90% invoice is raised, whether or not it has been paid yet.
        row.so_pending = (row.so_amount or 0) - so_invoiced

        if row.sales_order and row.sales_order == last_sales_order:
            # If it's the same order, blank out the text/link fields to avoid visual clutter
            row.customer = ""
            row.quotation = ""
            row.project = ""
            row.sales_order = ""
            # We do NOT blank out so_amount, so_received, so_balance here anymore.
        else:
            # New order, update the tracker
            last_sales_order = row.sales_order
            
        formatted_data.append(row)

    # Grand total row, computed here instead of relying on the report's client-side "add total
    # row" feature. That feature just sums every visible row's cell per column with no awareness
    # that this report deliberately repeats SO-level and invoice-level figures across rows for
    # readability - it would add the same order's/invoice's total in again for every row it
    # appears on. Summing from invoice_totals/so_totals instead counts each invoice and each
    # Sales Order exactly once.
    formatted_data.append({
        "customer": "Total",
        "quotation": "",
        "project": "",
        "sales_order": "",
        "invoice": "",
        "amount": sum(v["amount"] for v in invoice_totals.values()),
        "received_amount": sum(v["received"] for v in invoice_totals.values()),
        "balance": sum(v["balance"] for v in invoice_totals.values()),
        "so_amount": sum(v["amount"] for v in so_totals.values()),
        "so_received": sum(v["received"] for v in so_totals.values()),
        "so_balance": sum(v["balance"] for v in so_totals.values()),
        "so_pending": sum(v["amount"] - v["invoiced"] for v in so_totals.values()),
    })

    return formatted_data