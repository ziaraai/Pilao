"""The Factur-X XML of an invoice (ADR-060): UN/CEFACT CII D16B, profile EN 16931.

The elements follow the order of the schema (the tests check it against the XSD shipped with
``factur-x``). EN 16931 forbids a negative net price: a deduction is written as a negative
quantity at a positive price. A credit note is a TypeCode 381 with positive amounts and the
cancelled invoice as reference."""

from collections.abc import Mapping
from datetime import date
from decimal import Decimal
from typing import Any

from lxml import etree

from app.domain.crm_billing import line_total_cents
from app.exports.invoice_docx import FRANCHISE, REVERSE_CHARGE, InvoiceDocData

RSM = "urn:un:unece:uncefact:data:standard:CrossIndustryInvoice:100"
RAM = "urn:un:unece:uncefact:data:standard:ReusableAggregateBusinessInformationEntity:100"
UDT = "urn:un:unece:uncefact:data:standard:UnqualifiedDataType:100"
QDT = "urn:un:unece:uncefact:data:standard:QualifiedDataType:100"
NSMAP = {"rsm": RSM, "ram": RAM, "udt": UDT, "qdt": QDT}
EN16931 = "urn:cen.eu:en16931:2017"
UNIT_CODES = {"heure": "HUR", "jour": "DAY", "mois": "MON", "m²": "MTK", "ml": "MTR", "m³": "MTQ"}


def _el(parent: etree._Element, tag: str, text: str | None = None, **attrs: str) -> etree._Element:
    prefix, name = tag.split(":")
    node = etree.SubElement(parent, f"{{{NSMAP[prefix]}}}{name}", **attrs)
    if text is not None:
        node.text = text
    return node


def _amount(cents: int) -> str:
    return f"{Decimal(cents) / 100:.2f}"


def _percent(bp: int) -> str:
    return f"{Decimal(bp) / 100:.2f}"


def _date(parent: etree._Element, tag: str, d: date, qualified: bool = False) -> None:
    node = _el(parent, tag)
    _el(
        node,
        "qdt:DateTimeString" if qualified else "udt:DateTimeString",
        d.strftime("%Y%m%d"),
        format="102",
    )


def _category(d: InvoiceDocData, vat_bp: int) -> tuple[str, str | None]:
    if d.terms.get("vat_regime") == "franchise":
        return "E", FRANCHISE
    if d.reverse_charge:
        return "AE", REVERSE_CHARGE
    return ("S", None) if vat_bp > 0 else ("Z", None)


def _party(parent: etree._Element, tag: str, p: Mapping[str, Any]) -> None:
    node = _el(parent, tag)
    _el(node, "ram:Name", str(p.get("name") or ""))
    siren = p.get("siren") or (str(p["siret"])[:9] if p.get("siret") else None)
    if siren:
        org = _el(node, "ram:SpecifiedLegalOrganization")
        _el(org, "ram:ID", str(siren), schemeID="0002")
    address = _el(node, "ram:PostalTradeAddress")
    if p.get("postal_code"):
        _el(address, "ram:PostcodeCode", str(p["postal_code"]))
    if p.get("address_line"):
        _el(address, "ram:LineOne", str(p["address_line"]))
    if p.get("city"):
        _el(address, "ram:CityName", str(p["city"]))
    _el(address, "ram:CountryID", "FR")
    if p.get("email"):
        uri = _el(node, "ram:URIUniversalCommunication")
        _el(uri, "ram:URIID", str(p["email"]), schemeID="EM")
    if p.get("vat_number"):
        tax = _el(node, "ram:SpecifiedTaxRegistration")
        _el(tax, "ram:ID", str(p["vat_number"]), schemeID="VA")


def _note(parent: etree._Element, text: str, code: str | None = None) -> None:
    note = _el(parent, "ram:IncludedNote")
    _el(note, "ram:Content", text)
    if code:
        _el(note, "ram:SubjectCode", code)


def invoice_xml(d: InvoiceDocData) -> bytes:
    sign = -1 if d.credit else 1  # a credit note's amounts are written positive
    root = etree.Element(f"{{{RSM}}}CrossIndustryInvoice", nsmap=NSMAP)
    context = _el(root, "rsm:ExchangedDocumentContext")
    guideline = _el(context, "ram:GuidelineSpecifiedDocumentContextParameter")
    _el(guideline, "ram:ID", EN16931)

    doc = _el(root, "rsm:ExchangedDocument")
    _el(doc, "ram:ID", d.number)
    _el(doc, "ram:TypeCode", "381" if d.credit else "380")
    _date(doc, "ram:IssueDateTime", d.issued)
    if d.note:
        _note(doc, d.note)
    _note(doc, f"Pénalités de retard : {d.terms.get('penalty_text')}", "PMD")
    if d.terms.get("indemnity"):
        _note(doc, "Indemnité forfaitaire pour frais de recouvrement : 40 €", "PMT")
    _note(doc, "Pas d'escompte pour paiement anticipé", "AAB")

    trade = _el(root, "rsm:SupplyChainTradeTransaction")
    for n, line in enumerate(d.lines, start=1):
        price = sign * int(line["price_cents"])
        qty = Decimal(str(line["quantity"]))
        if price < 0:  # EN 16931: never a negative price
            price, qty = -price, -qty
        item = _el(trade, "ram:IncludedSupplyChainTradeLineItem")
        _el(_el(item, "ram:AssociatedDocumentLineDocument"), "ram:LineID", str(n))
        _el(_el(item, "ram:SpecifiedTradeProduct"), "ram:Name", str(line["label"]))
        agreement = _el(item, "ram:SpecifiedLineTradeAgreement")
        _el(_el(agreement, "ram:NetPriceProductTradePrice"), "ram:ChargeAmount", _amount(price))
        delivery = _el(item, "ram:SpecifiedLineTradeDelivery")
        unit = UNIT_CODES.get(str(line["unit"]), "C62")
        _el(delivery, "ram:BilledQuantity", f"{qty:.3f}", unitCode=unit)
        settlement = _el(item, "ram:SpecifiedLineTradeSettlement")
        tax = _el(settlement, "ram:ApplicableTradeTax")
        _el(tax, "ram:TypeCode", "VAT")
        _el(tax, "ram:CategoryCode", _category(d, int(line["vat_bp"]))[0])
        _el(tax, "ram:RateApplicablePercent", _percent(int(line["vat_bp"])))
        total = sign * line_total_cents(line["quantity"], line["price_cents"])
        summation = _el(settlement, "ram:SpecifiedTradeSettlementLineMonetarySummation")
        _el(summation, "ram:LineTotalAmount", _amount(total))

    agreement = _el(trade, "ram:ApplicableHeaderTradeAgreement")
    if d.service_code:
        _el(agreement, "ram:BuyerReference", d.service_code)
    _party(agreement, "ram:SellerTradeParty", d.seller)
    _party(agreement, "ram:BuyerTradeParty", d.buyer)
    if d.engagement_number:
        order = _el(agreement, "ram:BuyerOrderReferencedDocument")
        _el(order, "ram:IssuerAssignedID", d.engagement_number)

    _el(trade, "ram:ApplicableHeaderTradeDelivery")

    settlement = _el(trade, "ram:ApplicableHeaderTradeSettlement")
    _el(settlement, "ram:InvoiceCurrencyCode", "EUR")
    iban = str(d.seller.get("iban") or "").replace(" ", "")
    if iban and not d.credit:
        means = _el(settlement, "ram:SpecifiedTradeSettlementPaymentMeans")
        _el(means, "ram:TypeCode", "58")  # SEPA credit transfer
        _el(_el(means, "ram:PayeePartyCreditorFinancialAccount"), "ram:IBANID", iban)
        if d.seller.get("bic"):
            bank = _el(means, "ram:PayeeSpecifiedCreditorFinancialInstitution")
            _el(bank, "ram:BICID", str(d.seller["bic"]))
    for rate, base, vat in d.vat:
        code, reason = _category(d, rate)
        tax = _el(settlement, "ram:ApplicableTradeTax")
        _el(tax, "ram:CalculatedAmount", _amount(sign * vat))
        _el(tax, "ram:TypeCode", "VAT")
        if reason:
            _el(tax, "ram:ExemptionReason", reason)
        _el(tax, "ram:BasisAmount", _amount(sign * base))
        _el(tax, "ram:CategoryCode", code)
        _el(tax, "ram:RateApplicablePercent", _percent(rate))
    if d.period:
        period = _el(settlement, "ram:BillingSpecifiedPeriod")
        _date(period, "ram:StartDateTime", d.period[0])
        _date(period, "ram:EndDateTime", d.period[1])
    if d.due and not d.credit:
        terms = _el(settlement, "ram:SpecifiedTradePaymentTerms")
        _date(terms, "ram:DueDateDateTime", d.due)
    sums = _el(settlement, "ram:SpecifiedTradeSettlementHeaderMonetarySummation")
    _el(sums, "ram:LineTotalAmount", _amount(sign * d.total_ht_cents))
    _el(sums, "ram:TaxBasisTotalAmount", _amount(sign * d.total_ht_cents))
    _el(sums, "ram:TaxTotalAmount", _amount(sign * d.total_vat_cents), currencyID="EUR")
    _el(sums, "ram:GrandTotalAmount", _amount(sign * d.total_ttc_cents))
    _el(sums, "ram:DuePayableAmount", _amount(sign * d.total_ttc_cents))
    if d.credited:
        ref = _el(settlement, "ram:InvoiceReferencedDocument")
        _el(ref, "ram:IssuerAssignedID", str(d.credited.get("number")))
        issued_on = d.credited.get("issued_on")
        if issued_on:
            _date(ref, "ram:FormattedIssueDateTime", date.fromisoformat(str(issued_on)), True)
    return bytes(etree.tostring(root, xml_declaration=True, encoding="UTF-8"))
