# Odoo Medical Distribution

Custom Odoo 19 modules for a distributor of medical devices, protective equipment, diagnostics and
disinfectants. They cover what a generic ERP leaves to spreadsheets: shelf life on every lot, storage
conditions, certificates that expire, lot recalls, manufacturer letters for tenders, and a network of
regional dealers.

The modules were built for a medical distributor and generalized for publication. The demo data describes
an invented UK company: every name, product and number in it is made up.

![Tender pipeline of the demo company](docs/screenshots/pipeline.png)

## Modules

| Module | What it does |
| --- | --- |
| `medical_stock_quality` | Lots and shelf life, storage zones, temperature logs, product documents, recalls |
| `distribution_network` | Manufacturer agreements and authorization letters; dealers with tiers, regions, plans and consignment stock |
| `medical_distribution_demo` | Demo data: an invented distributor with stock, tenders, dealers and a recall |

## Quality and storage (`medical_stock_quality`)

- **Medical product card.** Kind, risk class, sterility, manufacturer and storage range (temperature,
  humidity, light, flammable). Cold-chain products are flagged automatically.
- **Shelf life per lot.** Residual shelf life in days and percent. An order can require a minimum, for
  example 80 % for a hospital framework agreement, and lots that are too old are not reserved for it.
- **Storage zones.** General, cold room, flammable and quarantine, each with its own range. A move that
  breaks the product's storage conditions is blocked.
- **Temperature logs.** Logger readings and manual rounds per zone. A reading out of range creates a task
  for the quality officer.
- **Product documents.** Declarations of conformity, certificates, instructions for use and test reports,
  with expiry tracking and renewal reminders.
- **Lot recalls.** Choose a lot: the recall lists every customer who received it, moves the remaining stock
  to quarantine and schedules a task to notify each customer.

![Medical tab of a product](docs/screenshots/product-medical-tab.png)

![Expiring and expired product documents](docs/screenshots/documents.png)

![A temperature excursion in the cold room](docs/screenshots/temperature-log.png)

![Recall of a lot, traced to the customers who received it](docs/screenshots/recall.png)

## Manufacturers and dealers (`distribution_network`)

- **Manufacturer agreements** with a validity term, exclusivity and territory. Expiring agreements become
  activities for the network manager.
- **Authorization letters** for a tender: requested from the opportunity, then received and valid until a
  date. An opportunity that still waits for a letter shows a warning.
- **Dealer tiers** (Partner, Silver, Gold), each with its own pricelist discount.
- **Dealer regions.** An opportunity from a dealer's region shows the region dealer.
- **Quarterly plans** against actual sales from confirmed orders.
- **Consignment stock** at the dealer, and portal access to the dealer's own orders and invoices.

![An opportunity waiting for a manufacturer letter](docs/screenshots/opportunity-letters.png)

![Quarterly dealer plans against actual sales](docs/screenshots/dealer-plans.png)

## Pricing the tenders

With the [Deal Calculator](https://github.com/CEOVolo/odoo-deal-calculator) installed, the demo prices its
tenders in calculator variants, and the won tender goes on to a quotation, a delivery and a won opportunity.

## Installation

Odoo 19, tested on the Community edition.

1. Put the module folders on your addons path.
2. Update the apps list and install **Medical Stock Quality** and/or **Distribution Network**.
3. Give users the groups they need: *Medical Stock: Quality Officer*, *Network: User* or *Network: Manager*.

Dependencies are standard Odoo modules: `stock`, `product_expiry`, `sale_stock`, `purchase_stock`, `mail`,
`crm`, `sale_management` and `portal`.

## Demo data

The demo module loads nothing on install. Run the seed once on a fresh database:

```bash
odoo db init medical-demo --country GB --language en_GB
odoo -d medical-demo -i medical_distribution_demo,deal_calc_owl --stop-after-init
echo 'env["medical.demo.seed"].run(demo_login="demo", demo_password="demo"); env.cr.commit()' \
    | odoo shell -d medical-demo --no-http
```

`deal_calc_owl` is optional. Dates are relative to the day of the run, so the data always looks current.

## Tests

```bash
odoo -d medical-test -i medical_stock_quality,distribution_network --test-enable \
    --test-tags=/medical_stock_quality,/distribution_network --stop-after-init
```

## License

LGPL-3, see [LICENSE](LICENSE).
