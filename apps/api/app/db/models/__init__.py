from app.db.models.ai_call import AiCall
from app.db.models.analysis import AnalysisComment, DceAnalysis, Requirement
from app.db.models.assistant import (
    AssistantCall,
    AssistantConversation,
    AssistantEntry,
    AssistantFile,
    AssistantNote,
    AssistantReminder,
)
from app.db.models.audit_log import AuditLog
from app.db.models.auth import AuthToken, LoginAttempt, UserSession
from app.db.models.bid import Bid, BidAnswer, DceFile, DcePage, DceVersion
from app.db.models.billing import CREDIT_KINDS, CreditEntry, CreditPrice, Plan
from app.db.models.client_request import (
    ClientRequest,
    ClientRequestFile,
    RequestOffer,
    RequestSettings,
)
from app.db.models.consultation_read import ConsultationRead
from app.db.models.crm import CrmClient, CrmContact, CrmContract, CrmNote, CrmSite
from app.db.models.crm_billing import (
    CrmInvoice,
    CrmInvoicePayment,
    CrmInvoiceReminder,
    OrgBillingSettings,
)
from app.db.models.crm_execution import (
    CrmAgent,
    CrmProduct,
    CrmProject,
    CrmSlot,
    CrmUsage,
    CrmVisit,
    CrmVisitAgent,
)
from app.db.models.crm_logistics import (
    CrmOrder,
    CrmOrderLine,
    CrmPickExtra,
    CrmPickItem,
    CrmPickLoad,
    CrmStockMove,
    CrmSupplier,
)
from app.db.models.data_request import DataRequest, PurgeLog
from app.db.models.dce_fetch import DceFetch
from app.db.models.dce_upload import DceUpload
from app.db.models.document import DOCUMENT_KINDS, WITH_AMOUNTS, GeneratedDocument
from app.db.models.feedback import Feedback
from app.db.models.file import File
from app.db.models.inbound_mail import InboundMail
from app.db.models.job import Job
from app.db.models.knowledge import DocumentChunk, KnowledgeDocument
from app.db.models.mailbox import OrgMailbox
from app.db.models.memoir import (
    ConformityItem,
    MarkerFill,
    Memoir,
    MemoirComment,
    MemoirSection,
    MemoirSectionRevision,
)
from app.db.models.organization import Organization
from app.db.models.past_award import BidPastAwards, TenderPastAwards
from app.db.models.platform import PlatformAdmin, PlatformAdminSession, PlatformAuditLog
from app.db.models.platform_setting import PlatformSetting
from app.db.models.pricing import (
    PriceService,
    PriceSheet,
    PricingRates,
    ProductivityRate,
    SurfaceRead,
)
from app.db.models.profile import (
    Certification,
    CompanyFact,
    CompanyPerson,
    CompanyProduct,
    CompanyProfile,
    CompanyReference,
    Equipment,
    HumanResource,
    ProfileSourceDismissal,
)
from app.db.models.profile_read import ProfileRead
from app.db.models.profile_suggestion import ProfileSuggestion
from app.db.models.quote import Quote
from app.db.models.quote_import import QuoteImport
from app.db.models.quote_link import QuoteLink, QuoteQuestion
from app.db.models.tender import (
    NOTICE_TYPES,
    Notification,
    Tender,
    TenderImport,
    TenderMatch,
)
from app.db.models.tender_dce import TenderDce, TenderDceFile
from app.db.models.user import User
from app.db.models.vault import ComplianceDocument

__all__ = [
    "CREDIT_KINDS",
    "DOCUMENT_KINDS",
    "NOTICE_TYPES",
    "WITH_AMOUNTS",
    "AiCall",
    "AnalysisComment",
    "AssistantCall",
    "AssistantConversation",
    "AssistantEntry",
    "AssistantFile",
    "AssistantNote",
    "AssistantReminder",
    "AuditLog",
    "AuthToken",
    "Bid",
    "BidAnswer",
    "BidPastAwards",
    "Certification",
    "ClientRequest",
    "ClientRequestFile",
    "CompanyFact",
    "CompanyPerson",
    "CompanyProduct",
    "CompanyProfile",
    "CompanyReference",
    "ComplianceDocument",
    "ConformityItem",
    "ConsultationRead",
    "CreditEntry",
    "CreditPrice",
    "CrmAgent",
    "CrmClient",
    "CrmContact",
    "CrmContract",
    "CrmInvoice",
    "CrmInvoicePayment",
    "CrmInvoiceReminder",
    "CrmNote",
    "CrmOrder",
    "CrmOrderLine",
    "CrmPickExtra",
    "CrmPickItem",
    "CrmPickLoad",
    "CrmProduct",
    "CrmProject",
    "CrmSite",
    "CrmSlot",
    "CrmStockMove",
    "CrmSupplier",
    "CrmUsage",
    "CrmVisit",
    "CrmVisitAgent",
    "DataRequest",
    "DceAnalysis",
    "DceFetch",
    "DceFile",
    "DcePage",
    "DceUpload",
    "DceVersion",
    "DocumentChunk",
    "Equipment",
    "Feedback",
    "File",
    "GeneratedDocument",
    "HumanResource",
    "InboundMail",
    "Job",
    "KnowledgeDocument",
    "LoginAttempt",
    "MarkerFill",
    "Memoir",
    "MemoirComment",
    "MemoirSection",
    "MemoirSectionRevision",
    "Notification",
    "OrgBillingSettings",
    "OrgMailbox",
    "Organization",
    "Plan",
    "PlatformAdmin",
    "PlatformAdminSession",
    "PlatformAuditLog",
    "PlatformSetting",
    "PriceService",
    "PriceSheet",
    "PricingRates",
    "ProductivityRate",
    "ProfileRead",
    "ProfileSourceDismissal",
    "ProfileSuggestion",
    "PurgeLog",
    "Quote",
    "QuoteImport",
    "QuoteLink",
    "QuoteQuestion",
    "RequestOffer",
    "RequestSettings",
    "Requirement",
    "SurfaceRead",
    "Tender",
    "TenderDce",
    "TenderDceFile",
    "TenderImport",
    "TenderMatch",
    "TenderPastAwards",
    "User",
    "UserSession",
]
