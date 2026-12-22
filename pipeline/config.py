"""Normalization map: standard line items <- SEC XBRL tags.

Each item lists XBRL tags in priority order. For one period, the pipeline
takes the first tag that has a value ("first"), or the largest value among
the tags ("max", used for revenue, where a company may tag both a total and
a subset).

kind:  "dur"  = a flow over a period (income statement, cash flow)
       "inst" = a balance at a date (balance sheet)
unit:  "USD", "USD/shares" (per-share), or "shares"
"""

ANNUAL_YEARS = 6        # 5 years of history + 1 base year for 5-year growth
QUARTERS = 12           # quarterly history kept for the app

ITEMS = {
    # ---------------- Income statement ----------------
    "revenue": dict(kind="dur", agg="max", label="Revenue", tags=[
        "Revenues",
        "RevenueFromContractWithCustomerExcludingAssessedTax",
        "RevenueFromContractWithCustomerIncludingAssessedTax",
        "SalesRevenueNet",
        "SalesRevenueGoodsNet",
        "RevenuesNetOfInterestExpense",
        "RegulatedAndUnregulatedOperatingRevenue",
        "ElectricUtilityRevenue",
        "RealEstateRevenueNet",
        "OperatingLeasesIncomeStatementLeaseRevenue",
        "OperatingLeaseLeaseIncome",   # REITs that tag rent here and only fees as contract revenue (CPT)
        "HealthCareOrganizationRevenue",
    ]),
    # Only used to estimate revenue when a company has no standard revenue tag (APA)
    "costs_total": dict(kind="dur", label="Total costs and expenses", tags=["CostsAndExpenses"]),
    "cost_of_revenue": dict(kind="dur", label="Cost of revenue", tags=[
        "CostOfRevenue",
        "CostOfGoodsAndServicesSold",
        "CostOfGoodsSold",
        "CostOfGoodsAndServiceExcludingDepreciationDepletionAndAmortization",
        "CostOfServices",
    ]),
    "gross_profit": dict(kind="dur", label="Gross profit", tags=["GrossProfit"]),
    "rnd": dict(kind="dur", label="R&D", tags=[
        "ResearchAndDevelopmentExpense",
        "ResearchAndDevelopmentExpenseExcludingAcquiredInProcessCost",
    ]),
    "sga": dict(kind="dur", label="SG&A", tags=[
        "SellingGeneralAndAdministrativeExpense",
    ]),
    "operating_income": dict(kind="dur", label="Operating income", tags=[
        "OperatingIncomeLoss",
    ]),
    "interest_expense": dict(kind="dur", label="Interest expense", tags=[
        "InterestExpense",
        "InterestExpenseNonoperating",
        "InterestExpenseDebt",
        "InterestAndDebtExpense",
        "InterestExpenseBorrowings",
    ]),
    "pretax_income": dict(kind="dur", label="Pretax income", tags=[
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesExtraordinaryItemsNoncontrollingInterest",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesMinorityInterestAndIncomeLossFromEquityMethodInvestments",
        "IncomeLossFromContinuingOperationsBeforeIncomeTaxesForeignAndDomestic",
    ]),
    "income_tax": dict(kind="dur", label="Income tax", tags=[
        "IncomeTaxExpenseBenefit",
    ]),
    "net_income": dict(kind="dur", label="Net income", tags=[
        "NetIncomeLoss",
        "NetIncomeLossAvailableToCommonStockholdersBasic",
        "ProfitLoss",
    ]),
    "eps_basic": dict(kind="dur", unit="USD/shares", label="EPS (basic)", tags=[
        "EarningsPerShareBasic",
        "EarningsPerShareBasicAndDiluted",
        "IncomeLossFromContinuingOperationsPerBasicShare",
    ]),
    "eps_diluted": dict(kind="dur", unit="USD/shares", label="EPS (diluted)", tags=[
        "EarningsPerShareDiluted",
        "EarningsPerShareBasicAndDiluted",
        "IncomeLossFromContinuingOperationsPerDilutedShare",
    ]),
    "shares_diluted": dict(kind="dur", unit="shares", label="Diluted shares (avg)", tags=[
        "WeightedAverageNumberOfDilutedSharesOutstanding",
        "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
    ]),
    "shares_basic": dict(kind="dur", unit="shares", label="Basic shares (avg)", tags=[
        "WeightedAverageNumberOfSharesOutstandingBasic",
        "WeightedAverageNumberOfShareOutstandingBasicAndDiluted",
    ]),
    "dps_declared": dict(kind="dur", unit="USD/shares", label="Dividends / share (declared)", tags=[
        "CommonStockDividendsPerShareDeclared",
        "CommonStockDividendsPerShareCashPaid",
    ]),
    # Banks: used to build revenue when no revenue tag exists
    "net_interest_income": dict(kind="dur", label="Net interest income", tags=[
        "InterestIncomeExpenseNet",
        "InterestIncomeExpenseAfterProvisionForLoanLoss",
    ]),
    "noninterest_income": dict(kind="dur", label="Noninterest income", tags=[
        "NoninterestIncome",
    ]),

    # ---------------- Cash flow ----------------
    "cfo": dict(kind="dur", label="Operating cash flow", tags=[
        "NetCashProvidedByUsedInOperatingActivities",
        "NetCashProvidedByUsedInOperatingActivitiesContinuingOperations",
    ]),
    "capex": dict(kind="dur", label="Capital expenditures", tags=[
        "PaymentsToAcquirePropertyPlantAndEquipment",
        "PaymentsToAcquireProductiveAssets",
        "PaymentsForCapitalImprovements",
        "PaymentsToAcquireOtherPropertyPlantAndEquipment",
        "PaymentsToDevelopRealEstateAssets",
    ]),
    "dna": dict(kind="dur", label="Depreciation & amortization", tags=[
        "DepreciationDepletionAndAmortization",
        "DepreciationAmortizationAndAccretionNet",
        "DepreciationAndAmortization",
        "DepreciationAmortizationAndOther",
        "Depreciation",
    ]),
    "interest_paid": dict(kind="dur", label="Interest paid (cash)", tags=["InterestPaidNet", "InterestPaid"]),
    "sbc": dict(kind="dur", label="Stock-based compensation", tags=[
        "ShareBasedCompensation",
        "AllocatedShareBasedCompensationExpense",
    ]),
    "dividends_paid": dict(kind="dur", label="Dividends paid", tags=[
        "PaymentsOfDividendsCommonStock",
        "PaymentsOfDividends",
        "PaymentsOfOrdinaryDividends",
    ]),
    "buybacks": dict(kind="dur", label="Share buybacks", tags=[
        "PaymentsForRepurchaseOfCommonStock",
        "PaymentsForRepurchaseOfEquity",
    ]),

    # ---------------- Balance sheet ----------------
    "cash": dict(kind="inst", label="Cash & equivalents", tags=[
        "CashAndCashEquivalentsAtCarryingValue",
        "CashCashEquivalentsRestrictedCashAndRestrictedCashEquivalents",
        "CashAndDueFromBanks",
        "Cash",
    ]),
    "st_investments": dict(kind="inst", label="Short-term investments", tags=[
        "ShortTermInvestments",
        "MarketableSecuritiesCurrent",
        "AvailableForSaleSecuritiesDebtSecuritiesCurrent",
    ]),
    "receivables": dict(kind="inst", label="Receivables", tags=[
        "AccountsReceivableNetCurrent",
        "ReceivablesNetCurrent",
        "AccountsNotesAndLoansReceivableNetCurrent",
    ]),
    "inventory": dict(kind="inst", label="Inventory", tags=[
        "InventoryNet",
        "InventoryGross",
        "InventoryFinishedGoodsNetOfReserves",
    ]),
    "current_assets": dict(kind="inst", label="Current assets", tags=["AssetsCurrent"]),
    "ppe": dict(kind="inst", label="PP&E (net)", tags=[
        "PropertyPlantAndEquipmentNet",
        "PropertyPlantAndEquipmentAndFinanceLeaseRightOfUseAssetAfterAccumulatedDepreciationAndAmortization",
    ]),
    "goodwill": dict(kind="inst", label="Goodwill", tags=["Goodwill"]),
    "intangibles": dict(kind="inst", label="Intangibles", tags=[
        "IntangibleAssetsNetExcludingGoodwill",
        "FiniteLivedIntangibleAssetsNet",
    ]),
    "total_assets": dict(kind="inst", label="Total assets", tags=["Assets"]),
    "accounts_payable": dict(kind="inst", label="Accounts payable", tags=[
        "AccountsPayableCurrent",
        "AccountsPayableAndAccruedLiabilitiesCurrent",
    ]),
    "current_liabilities": dict(kind="inst", label="Current liabilities", tags=["LiabilitiesCurrent"]),
    "debt_current": dict(kind="inst", label="Debt (current)", tags=[
        "DebtCurrent",
        "LongTermDebtAndCapitalLeaseObligationsCurrent",
    ]),
    "ltd_current": dict(kind="inst", label="LT debt due in 1 yr", tags=[
        "LongTermDebtCurrent",
        "LongTermDebtAndCapitalLeaseObligationsCurrent",
    ]),
    "st_borrowings": dict(kind="inst", label="Short-term borrowings", tags=[
        "ShortTermBorrowings",
        "CommercialPaper",
    ]),
    "ltd_noncurrent": dict(kind="inst", label="Long-term debt", tags=[
        "LongTermDebtNoncurrent",
        "LongTermDebtAndCapitalLeaseObligations",
    ]),
    "ltd_total": dict(kind="inst", label="Long-term debt (incl. current)", tags=[
        "LongTermDebt",
        "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities",
        "DebtInstrumentCarryingAmount",
        "DebtLongtermAndShorttermCombinedAmount",
    ]),
    # Other debt lines, used only when the standard debt tags are missing (common for REITs)
    "debt_and_leases": dict(kind="inst", label="Debt and finance leases", tags=["DebtAndCapitalLeaseObligations"]),
    "secured_debt": dict(kind="inst", label="Secured debt", tags=["SecuredDebt"]),
    "unsecured_debt": dict(kind="inst", label="Unsecured debt", tags=["UnsecuredDebt"]),
    "senior_notes": dict(kind="inst", label="Senior notes", tags=["SeniorNotes"]),
    "senior_notes_cur": dict(kind="inst", label="Senior notes (current)", tags=["SeniorNotesCurrent"]),
    "notes_payable": dict(kind="inst", label="Notes payable", tags=["NotesPayable", "OtherNotesPayable", "LongTermNotesPayable"]),
    "notes_payable_cur": dict(kind="inst", label="Notes payable (current)", tags=["NotesPayableCurrent"]),
    "conv_debt": dict(kind="inst", label="Convertible debt", tags=["ConvertibleDebtNoncurrent", "ConvertibleNotesPayable", "ConvertibleLongTermNotesPayable"]),
    "conv_debt_cur": dict(kind="inst", label="Convertible debt (current)", tags=["ConvertibleDebtCurrent", "ConvertibleNotesPayableCurrent"]),
    "credit_lines": dict(kind="inst", label="Lines of credit", tags=["LineOfCredit", "LongTermLineOfCredit", "OtherBorrowings"]),
    "subordinated_debt": dict(kind="inst", label="Subordinated debt", tags=["SubordinatedDebt"]),
    # Evidence that a company has debt (values not used), for the debt-free test
    "debt_evidence": dict(kind="inst", label="Debt (evidence)", tags=[
        "LongTermDebtMaturitiesRepaymentsOfPrincipalInNextTwelveMonths", "LongTermDebtFairValue",
        "DebtInstrumentFaceAmount"]),
    "total_liabilities": dict(kind="inst", label="Total liabilities", tags=["Liabilities"]),
    "equity": dict(kind="inst", label="Shareholders' equity", tags=[
        "StockholdersEquity",
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
    ]),
    "equity_total": dict(kind="inst", label="Equity incl. NCI", tags=[
        "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest",
        "StockholdersEquity",
    ]),
    "liabilities_and_equity": dict(kind="inst", label="Liabilities & equity", tags=[
        "LiabilitiesAndStockholdersEquity",
    ]),
    "retained_earnings": dict(kind="inst", label="Retained earnings", tags=[
        "RetainedEarningsAccumulatedDeficit",
    ]),
    "shares_out_bs": dict(kind="inst", unit="shares", label="Shares outstanding (balance sheet)", tags=[
        "CommonStockSharesOutstanding",
    ]),
}

# Cover-page shares outstanding (dei taxonomy). Summed across share classes.
DEI_SHARES = "EntityCommonStockSharesOutstanding"

# Statement layout for the app (order of rows)
STATEMENTS = {
    "income": ["revenue", "cost_of_revenue", "gross_profit", "rnd", "sga", "operating_income",
               "interest_expense", "pretax_income", "income_tax", "net_income", "ebitda",
               "eps_basic", "eps_diluted", "shares_diluted", "dps_declared"],
    "balance": ["cash", "st_investments", "receivables", "inventory", "current_assets", "ppe",
                "goodwill", "intangibles", "total_assets", "accounts_payable", "current_liabilities",
                "total_debt", "total_liabilities", "equity", "retained_earnings", "shares_out_bs"],
    "cashflow": ["cfo", "capex", "fcf", "dna", "sbc", "dividends_paid", "buybacks"],
}

DERIVED_LABELS = {
    "ebitda": "EBITDA",
    "ebit": "EBIT",
    "fcf": "Free cash flow",
    "total_debt": "Total debt",
    "net_debt": "Net debt",
}

PER_SHARE_ITEMS = {k for k, v in ITEMS.items() if v.get("unit") == "USD/shares"}
SHARE_COUNT_ITEMS = {k for k, v in ITEMS.items() if v.get("unit") == "shares"}

FORMS_OK = {"10-K", "10-K/A", "10-Q", "10-Q/A", "10-KT", "10-KT/A", "20-F", "20-F/A", "40-F"}
