frappe.query_reports["Customer Lifecycle Billing"] = {
	"filters": [
		{
			"fieldname": "customer",
			"label": __("Customer"),
			"fieldtype": "Link",
			"options": "Customer"
		},
		{
			"fieldname": "quotation",
			"label": __("Quotation"),
			"fieldtype": "Link",
			"options": "Quotation",
			// Each of Quotation/Sales Order/Invoice is scoped by whichever of the other two (plus
			// Customer) is already picked, matching the report's own invoice -> Sales Order ->
			// Quotation join rather than each doctype's own `customer` field - a Quotation's own
			// party, for instance, can differ from the customer its Sales Order was billed under.
			"get_query": function () {
				return {
					query: "cen_contracting.cen_contracting.report.customer_lifecycle_billing.customer_lifecycle_billing.quotation_query",
					filters: {
						customer: frappe.query_report.get_filter_value('customer'),
						sales_order: frappe.query_report.get_filter_value('sales_order')
					}
				};
			}
		},
		{
			"fieldname": "sales_order",
			"label": __("Sales Order"),
			"fieldtype": "Link",
			"options": "Sales Order",
			"get_query": function () {
				return {
					query: "cen_contracting.cen_contracting.report.customer_lifecycle_billing.customer_lifecycle_billing.sales_order_query",
					filters: {
						customer: frappe.query_report.get_filter_value('customer'),
						quotation: frappe.query_report.get_filter_value('quotation')
					}
				};
			}
		},
		{
			"fieldname": "invoice",
			"label": __("Sales Invoice"),
			"fieldtype": "Link",
			"options": "Sales Invoice",
			"get_query": function () {
				return {
					query: "cen_contracting.cen_contracting.report.customer_lifecycle_billing.customer_lifecycle_billing.invoice_query",
					filters: {
						customer: frappe.query_report.get_filter_value('customer'),
						quotation: frappe.query_report.get_filter_value('quotation'),
						sales_order: frappe.query_report.get_filter_value('sales_order')
					}
				};
			}
		}
	],
	// The report appends its own correctly-computed grand total row (one per invoice and one per
	// Sales Order, not once per displayed line) - frappe-datatable's own total row would just sum
	// every visible cell per column, counting the same order's/invoice's figures again for every
	// row they're repeated on for readability.
	"add_total_row": false
};