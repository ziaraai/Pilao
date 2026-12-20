"""The Factur-X XML of an invoice (lot 3): valid against the EN 16931 schema, with the totals,
the parties, a negative line and a credit note written the way the standard wants."""

from facturx import xml_check_xsd
from lxml import etree

from app.exports.facturx_xml import invoice_xml
from tests.exports.invoice_samples import NS, sample, sample_credit


def find(node: etree._Element, path: str) -> str | None:
    return node.findtext(path, namespaces=NS)


def categories(xml: bytes) -> set[tuple[str | None, str | None]]:
    root = etree.fromstring(xml)
    taxes = root.findall(".//ram:ApplicableHeaderTradeSettlement/ram:ApplicableTradeTax", NS)
    return {(find(t, "ram:CategoryCode"), find(t, "ram:ExemptionReason")) for t in taxes}


def test_the_xml_is_valid_en16931_and_carries_the_totals() -> None:
    xml = invoice_xml(sample())
    assert xml_check_xsd(xml, flavor="factur-x", level="en16931")
    root = etree.fromstring(xml)
    assert find(root, "rsm:ExchangedDocument/ram:ID") == "F-2027-0001"
    assert find(root, "rsm:ExchangedDocument/ram:TypeCode") == "380"
    assert find(root, ".//ram:GrandTotalAmount") == "163.00"
    assert find(root, ".//ram:TaxBasisTotalAmount") == "140.00"
    seller_vat = ".//ram:SellerTradeParty/ram:SpecifiedTaxRegistration/ram:ID"
    assert find(root, seller_vat) == "FR44732829320"
    buyer_siren = ".//ram:BuyerTradeParty/ram:SpecifiedLegalOrganization/ram:ID"
    assert find(root, buyer_siren) == "404833048"
    assert find(root, ".//ram:BuyerReference") == "SERV1"
    assert find(root, ".//ram:BuyerOrderReferencedDocument/ram:IssuerAssignedID") == "EJ-42"
    assert find(root, ".//ram:IBANID") == "FR7630006000011234567890189"
    assert find(root, ".//ram:DueDateDateTime/udt:DateTimeString") == "20270211"
    units = [q.get("unitCode") for q in root.findall(".//ram:BilledQuantity", NS)]
    assert units == ["C62", "HUR", "C62"]


def test_a_negative_line_has_a_negative_quantity_and_a_positive_price() -> None:
    root = etree.fromstring(invoice_xml(sample()))
    line = root.findall(".//ram:IncludedSupplyChainTradeLineItem", NS)[2]
    assert find(line, ".//ram:BilledQuantity") == "-1.000"
    assert find(line, ".//ram:ChargeAmount") == "10.00"
    assert find(line, ".//ram:LineTotalAmount") == "-10.00"


def test_a_credit_note_is_381_with_positive_amounts() -> None:
    xml = invoice_xml(sample_credit())
    root = etree.fromstring(xml)
    assert xml_check_xsd(xml, flavor="factur-x", level="en16931")
    assert find(root, "rsm:ExchangedDocument/ram:TypeCode") == "381"
    assert find(root, ".//ram:GrandTotalAmount") == "163.00"
    assert find(root, ".//ram:InvoiceReferencedDocument/ram:IssuerAssignedID") == "F-2027-0001"


def test_franchise_and_reverse_charge_categories() -> None:
    franchise = invoice_xml(sample(regime="franchise"))
    assert xml_check_xsd(franchise, flavor="factur-x", level="en16931")
    assert categories(franchise) == {("E", "TVA non applicable, art. 293 B du CGI")}
    assert categories(invoice_xml(sample(reverse_charge=True))) == {("AE", "Autoliquidation")}
    assert categories(invoice_xml(sample())) == {("S", None)}
