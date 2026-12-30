"""« Il faut qu'il ait accès à toutes les fonctionnalités » (ADR-097): what a person changes on
the screens, the assistant changes too. A new route that writes fails here until a tool does the
same, or until the reason why it stays on the screen is written."""

from app.main import app
from app.services.assistant.tools import TOOLS

# Not a company's own screens: the operator, the accounts, the assistant itself, the pages of
# the agents and of the clients.
ELSEWHERE = (
    "/admin",
    "/dce-desk",
    "/public",
    "/auth",
    "/assistant",
    "/voice",
    "/agent",
    "/quote-page",
)
ELSEWHERE += ("/client-requests", "/health")
ELSEWHERE += ("/_test",)  # the throw-away routes of tests/api/test_tenancy.py

BY_TOOL = {
    "create_tender": "POST /bids",
    "change_tender": "PATCH /bids/{bid_id}",
    "tender_details": """
        DELETE /bids/{bid_id}
        POST /bids/{bid_id}/archive
        POST /bids/{bid_id}/deadline
        PUT /bids/{bid_id}/dce/source
        PATCH /dce-files/{file_id}
        PUT /bids/{bid_id}/surfaces
        POST /bids/{bid_id}/consultation-read
        POST /crm/bids/{bid_id}/contract
    """,
    "rerun_analysis": "POST /bids/{bid_id}/analysis",
    "note_on_tender": "POST /bids/{bid_id}/analysis/comments",
    "settle_comment": """
        DELETE /bids/{bid_id}/analysis/comments/{comment_id}
        POST /bids/{bid_id}/analysis/comments/{comment_id}/keep
        POST /bids/{bid_id}/analysis/comments/{comment_id}/validate
    """,
    "work_on_tender": """
        POST /bids/{bid_id}/dce/library
        POST /bids/{bid_id}/dce/retrieve
        POST /bids/{bid_id}/documents/{kind}
        POST /bids/{bid_id}/commitments/{dce_file_id}
        POST /bids/{bid_id}/missing/regenerate-documents
        POST /bids/{bid_id}/memoir
        POST /memoirs/{memoir_id}/exports
        POST /memoirs/{memoir_id}/generate
    """,
    "fill_missing": """
        PUT /bids/{bid_id}/documents/answers
        POST /bids/{bid_id}/missing/answer
        POST /bids/{bid_id}/to-fill/answer
        POST /bids/{bid_id}/to-fill/accept
        POST /bids/{bid_id}/to-fill/keep
        POST /bids/{bid_id}/missing/fill
        POST /bids/{bid_id}/missing/remove
    """,
    "who_won": "POST /bids/{bid_id}/past-awards POST /tenders/{tender_id}/past-awards",
    "follow_notice": """
        POST /tenders/{tender_id}/dismiss
        POST /tenders/{tender_id}/restore
        POST /tenders/{tender_id}/track
    """,
    "price_tender": """
        POST /bids/{bid_id}/prices/{dce_file_id}/read
        POST /bids/{bid_id}/quote
        POST /bids/{bid_id}/surfaces/apply
        POST /bids/{bid_id}/surfaces/read
        PUT /price-sheets/{sheet_id}
        POST /price-sheets/{sheet_id}/export
        POST /profile/cadences
    """,
    "change_memoir": """
        PUT /memoir-sections/{section_id}
        POST /memoir-sections/{section_id}/comments
        POST /memoir-comments/{comment_id}/undo
    """,
    "rewrite_chapter": "POST /memoir-sections/{section_id}/regenerate",
    "memoir_plan": """
        PUT /memoirs/{memoir_id}/outline
        PUT /memoirs/{memoir_id}/references
        POST /memoirs/{memoir_id}/conformity
        POST /memoirs/{memoir_id}/review
        PUT /memoirs/{memoir_id}/layout
        POST /memoir-sections/{section_id}/revisions/{revision_id}/restore
        POST /memoir-sections/{section_id}/read
        POST /memoir-sections/{section_id}/confirm
        POST /memoir-comments/{comment_id}/keep
    """,
    "dce_mail": """
        DELETE /dce-mail/inbox/{mail_id}
        POST /dce-mail/inbox/{mail_id}/file
        POST /dce-mail/inbox/{mail_id}/new-bid
        DELETE /dce-mail/notices/{mail_id}
    """,
    "place_files": """
        POST /bids/{bid_id}/dce
        POST /knowledge
        POST /vault
    """,
    "line_from_file": """
        POST /profile/reads
        POST /profile/reads/{read_id}/read
        POST /profile/reads/{read_id}/save
        DELETE /profile/reads/{read_id}
    """,
    "word_to_fill": """
        POST /bids/{bid_id}/to-fill/word
        POST /bids/{bid_id}/to-fill/word/save
        POST /profile/word
        POST /profile/word/save
    """,
    "import_quote": """
        POST /crm/quote-imports
        POST /crm/quote-imports/{import_id}/read
        POST /crm/quote-imports/{import_id}/save
    """,
    "manage_paper": """
        PUT /vault/{doc_id}/confirm
        POST /vault/{doc_id}/reread
        DELETE /vault/{doc_id}
        PATCH /knowledge/{doc_id}
        POST /knowledge/{doc_id}/reindex
        DELETE /knowledge/{doc_id}
    """,
    "change_company": """
        PUT /profile/company
        PUT /profile/headcount
        POST /profile/headcount/same
        POST /profile/headcount/apart
    """,
    "change_search": "PUT /profile",
    "profile_line": """
        POST /profile/certifications
        PUT /profile/certifications/{item_id}
        DELETE /profile/certifications/{item_id}
        POST /profile/equipment
        PUT /profile/equipment/{item_id}
        DELETE /profile/equipment/{item_id}
        POST /profile/human-resources
        PUT /profile/human-resources/{item_id}
        DELETE /profile/human-resources/{item_id}
        POST /profile/references
        PUT /profile/references/{item_id}
        DELETE /profile/references/{item_id}
        POST /profile/people
        PUT /profile/people/{item_id}
        DELETE /profile/people/{item_id}
        POST /profile/products
        PUT /profile/products/{item_id}
        DELETE /profile/products/{item_id}
        POST /profile/facts
        PUT /profile/facts/{item_id}
        DELETE /profile/facts/{item_id}
        PUT /profile/commitments/{key}
    """,
    "profile_and_crm": """
        POST /profile/crm-proposals/accept
        POST /profile/crm-proposals/dismiss
        POST /profile/crm-proposals/again
        POST /crm/stock/profile-lines
    """,
    "profile_proposals": """
        POST /profile/suggestions/accept
        POST /profile/suggestions/read
        POST /profile/suggestions/{suggestion_id}/dismiss
    """,
    "change_prices": "PUT /profile/cadences PUT /profile/rates PUT /profile/services",
    "dce_robot": "PUT /profile/dce-retrieval",
    "members": """
        POST /organization/members
        PATCH /organization/members/{user_id}
        DELETE /organization/members/{user_id}
        POST /organization/members/{user_id}/resend
    """,
    "document_settings": "PUT /document-settings",
    "billing_settings": "PUT /crm/billing-settings",
    "create_client": "POST /crm/clients",
    "edit_client": """
        PUT /crm/clients/{client_id}
        DELETE /crm/clients/{client_id}
        POST /crm/clients/{client_id}/contacts
        PUT /crm/contacts/{contact_id}
        POST /crm/clients/{client_id}/notes
    """,
    "client_details": """
        POST /crm/clients/{client_id}/sites
        PUT /crm/sites/{site_id}
        DELETE /crm/sites/{site_id}
        DELETE /crm/contacts/{contact_id}
        DELETE /crm/notes/{note_id}
    """,
    "draft_quote": "POST /crm/quotes",
    "change_lines": """
        PUT /crm/quotes/{quote_id}
        PUT /crm/invoices/{invoice_id}
        PUT /bids/{bid_id}/quote
    """,
    "change_quote": """
        POST /crm/quotes/{quote_id}/contract
        POST /crm/quotes/{quote_id}/copy
        POST /crm/quotes/{quote_id}/link
        POST /crm/quotes/{quote_id}/project
        POST /crm/quotes/{quote_id}/questions/{question_id}/answered
        PUT /crm/quotes/{quote_id}/stage
        DELETE /crm/quotes/{quote_id}
    """,
    "send_document": """
        POST /crm/quotes/{quote_id}/send
        POST /crm/invoices/{invoice_id}/send
        POST /crm/invoices/{invoice_id}/reminders
        POST /crm/orders/{order_id}/send
    """,
    "draft_invoice": """
        POST /crm/invoices
        POST /crm/contracts/{contract_id}/invoices
        POST /crm/projects/{project_id}/invoices
        POST /crm/quotes/{quote_id}/invoices
    """,
    "change_invoice": """
        DELETE /crm/invoices/{invoice_id}
        POST /crm/invoices/{invoice_id}/cancel
        POST /crm/invoices/{invoice_id}/copy
        POST /crm/invoices/{invoice_id}/issue
        POST /crm/invoices/{invoice_id}/mark-sent
        POST /crm/invoices/{invoice_id}/payments
        DELETE /crm/invoices/{invoice_id}/payments/{payment_id}
    """,
    "put_back": """
        POST /bids/{bid_id}/restore
        POST /crm/clients/{client_id}/restore
        POST /crm/agents/{agent_id}/restore
        POST /crm/products/{product_id}/restore
        POST /crm/suppliers/{supplier_id}/restore
    """,
    "change_supplier": """
        POST /crm/suppliers
        PUT /crm/suppliers/{supplier_id}
        DELETE /crm/suppliers/{supplier_id}
    """,
    "write_order": "POST /crm/orders PUT /crm/orders/{order_id}",
    "change_order": """
        POST /crm/orders/prepare
        DELETE /crm/orders/{order_id}
        POST /crm/orders/{order_id}/cancel
        POST /crm/orders/{order_id}/close
        POST /crm/orders/{order_id}/place
        POST /crm/orders/{order_id}/receive
        PUT /crm/orders/{order_id}/lines/{line_id}/received
        POST /crm/orders/{order_id}/ordered-other
        PUT /crm/orders/{order_id}/terms
    """,
    "create_product": "POST /crm/products",
    "change_product": "PUT /crm/products/{product_id} DELETE /crm/products/{product_id}",
    "change_stock": """
        POST /crm/products/{product_id}/adjust
        POST /crm/products/{product_id}/count
        POST /crm/stock/inventory
    """,
    "create_agent": "POST /crm/agents",
    "change_agent": """
        PUT /crm/agents/{agent_id}
        DELETE /crm/agents/{agent_id}
        POST /crm/agents/{agent_id}/link
        DELETE /crm/agents/{agent_id}/link
    """,
    "create_contract": "POST /crm/contracts",
    "change_contract": "PUT /crm/contracts/{contract_id}",
    "set_rhythm": "PUT /crm/contracts/{contract_id}/schedule",
    "usual_items": "PUT /crm/contracts/{contract_id}/picks PUT /crm/projects/{project_id}/picks",
    "create_project": "POST /crm/projects",
    "change_project": "PUT /crm/projects/{project_id}",
    "change_work": """
        PUT /crm/contracts/{contract_id}/status
        DELETE /crm/contracts/{contract_id}
        POST /crm/projects/{project_id}/cancel
        POST /crm/projects/{project_id}/finish
        POST /crm/projects/{project_id}/reopen
        DELETE /crm/projects/{project_id}
    """,
    "change_visit": """
        POST /crm/contracts/{contract_id}/visits
        POST /crm/projects/{project_id}/visits
        PUT /crm/visits/{visit_id}
        POST /crm/visits/{visit_id}/cancel
        POST /crm/visits/{visit_id}/done
        POST /crm/visits/{visit_id}/restore
    """,
    "visit_details": """
        PUT /crm/visits/{visit_id}/clock/{agent_id}
        POST /crm/visits/{visit_id}/usages
        DELETE /crm/visits/{visit_id}/usages/{usage_id}
        POST /crm/visits/{visit_id}/picks
        DELETE /crm/visits/{visit_id}/picks/extras/{extra_id}
        POST /crm/visits/{visit_id}/picks/{product_id}/load
        DELETE /crm/visits/{visit_id}/picks/{product_id}/load
        POST /crm/visits/{visit_id}/picks/{product_id}/return
        POST /crm/picks/load
    """,
    "client_requests": """
        PUT /crm/requests/settings
        POST /crm/requests/{offer_id}/decline
        POST /crm/requests/{offer_id}/send
    """,
    "open_file": """
        POST /bids/{bid_id}/quote/download
        POST /crm/quotes/{quote_id}/download
        POST /crm/invoices/{invoice_id}/download
        POST /crm/orders/{order_id}/download
    """,
}

ON_THE_SCREEN = {
    "un mot de passe ne se dit jamais dans une conversation": """
        PUT /mailbox
        DELETE /mailbox
        POST /mailbox/guess
        POST /mailbox/test
    """,
    "fermer l'espace de l'entreprise ou en sortir toutes les données : l'administrateur, son mot "
    "de passe à la main": """
        POST /organization/deletion
        DELETE /organization/deletion
        POST /organization/exports
    """,
    "un tableau de plusieurs centaines de lignes se relit à l'écran avant d'entrer": """
        POST /crm/clients/import
        POST /profile/equipment/import
        POST /profile/human-resources/import
        POST /profile/references/import
    """,
    "un gros DCE part en morceaux depuis l'écran, avec son avancement": """
        POST /bids/{bid_id}/dce/uploads
        DELETE /bids/{bid_id}/dce/uploads/{upload_id}
        POST /bids/{bid_id}/dce/uploads/{upload_id}/complete
        PUT /bids/{bid_id}/dce/uploads/{upload_id}/parts/{number}
    """,
    "Pilao refait le fichier tout seul ; le bouton sert après une panne": """
        POST /crm/invoices/{invoice_id}/file
        POST /crm/orders/{order_id}/file
    """,
    "la page elle-même : ce qui a été vu, un aperçu, un fichier attaché, un import abandonné, une "
    "carte repliée": """
        PUT /profile/essentials
        POST /crm/quotes/{quote_id}/seen
        POST /tenders/{tender_id}/view
        POST /document-settings/preview
        POST /files
        DELETE /files/{file_id}
        DELETE /crm/quote-imports/{import_id}
    """,
    "l'avis de la personne sur Pilao": "POST /feedback",
}


def listed(texts: dict[str, str]) -> list[str]:
    words = " ".join(texts.values()).split()
    return [f"{verb} {path}" for verb, path in zip(words[::2], words[1::2], strict=True)]


def test_what_a_person_changes_on_the_screens_the_assistant_changes_too() -> None:
    writes = {
        f"{verb.upper()} {path}"
        for path, verbs in app.openapi()["paths"].items()
        if not path.startswith(ELSEWHERE)
        for verb in verbs
        if verb != "get"
    }
    known = listed(BY_TOOL) + listed(ON_THE_SCREEN)
    assert len(known) == len(set(known)), "a route is written twice"
    new = sorted(writes - set(known))
    assert not new, f"no tool of the assistant does it, and no reason is written: {new}"
    assert not sorted(set(known) - writes), "routes that no longer exist"
    assert set(BY_TOOL) <= set(TOOLS)
