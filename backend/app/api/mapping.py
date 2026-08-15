from fastapi import APIRouter, HTTPException
from pydantic import BaseModel, Field

from app.api.settings import resolve_runtime_paths
from app.services.builtin_mapping_templates import list_builtin_mapping_templates
from app.services.field_mapping import (
    FieldMappingRequest,
    FieldMappingTemplateRequest,
    apply_field_mapping,
    get_mapping_template,
    list_mapping_templates,
    preview_field_mapping,
    save_mapping_template,
)
from app.services.mapping_suggest import suggest_field_mapping
from app.services.nat_schema import NAT_SOURCE_SCHEMAS, NatSourceSchema


router = APIRouter(tags=["imports"])
case_router = APIRouter(prefix="/api/cases/{case_id}/imports/mapping")
schema_router = APIRouter(prefix="/api/imports/mapping")


class MappingRequest(BaseModel):
    evidence_id: str
    target_source_type: str
    column_map: dict[str, str]
    constants: dict[str, str] = Field(default_factory=dict)
    transforms: dict[str, dict[str, object]] = Field(default_factory=dict)
    time_format: str | None = None
    preview_limit: int = Field(default=20, ge=0, le=100)


class MappingTemplateRequest(BaseModel):
    name: str
    target_source_type: str
    column_map: dict[str, str]
    constants: dict[str, str] = Field(default_factory=dict)
    transforms: dict[str, dict[str, object]] = Field(default_factory=dict)
    time_format: str | None = None


class MappingSuggestRequest(BaseModel):
    evidence_id: str
    preview_limit: int = Field(default=20, ge=0, le=100)


@schema_router.get("/schema")
def mapping_schema():
    return {
        "canonical_schema_version": "v1",
        "source_types": {
            source_type: _serialize_schema(schema)
            for source_type, schema in NAT_SOURCE_SCHEMAS.items()
        },
    }


@schema_router.get("/builtin-templates")
def builtin_mapping_templates():
    return list_builtin_mapping_templates(resolve_runtime_paths())


@case_router.post("/preview")
def preview_mapping(case_id: str, request: MappingRequest):
    try:
        return preview_field_mapping(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            request=_to_service_request(request),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@case_router.post("/apply")
def apply_mapping(case_id: str, request: MappingRequest):
    try:
        return apply_field_mapping(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            request=_to_service_request(request),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@case_router.post("/suggest")
def suggest_mapping(case_id: str, request: MappingSuggestRequest):
    try:
        return suggest_field_mapping(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            evidence_id=request.evidence_id,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@case_router.post("/templates")
def save_template(case_id: str, request: MappingTemplateRequest):
    try:
        return save_mapping_template(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            request=_to_template_service_request(request),
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@case_router.get("/templates")
def list_templates(case_id: str):
    try:
        return list_mapping_templates(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


@case_router.get("/templates/{template_id}")
def get_template(case_id: str, template_id: str):
    try:
        return get_mapping_template(
            runtime=resolve_runtime_paths(),
            case_id=case_id,
            template_id=template_id,
        )
    except FileNotFoundError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def _serialize_schema(schema: NatSourceSchema) -> dict[str, object]:
    return {
        "source_type": schema.source_type,
        "required_for_import": list(schema.required_for_import),
        "consumed_by_nat_trace": list(schema.consumed_by_nat_trace),
        "optional": list(schema.optional),
        "normalized_csv_fields": list(schema.normalized_csv_fields),
    }


def _to_service_request(request: MappingRequest) -> FieldMappingRequest:
    return FieldMappingRequest(
        evidence_id=request.evidence_id,
        target_source_type=request.target_source_type,
        column_map=request.column_map,
        constants=request.constants,
        transforms=request.transforms,
        time_format=request.time_format,
        preview_limit=request.preview_limit,
    )


def _to_template_service_request(
    request: MappingTemplateRequest,
) -> FieldMappingTemplateRequest:
    return FieldMappingTemplateRequest(
        name=request.name,
        target_source_type=request.target_source_type,
        column_map=request.column_map,
        constants=request.constants,
        transforms=request.transforms,
        time_format=request.time_format,
    )


router.include_router(schema_router)
router.include_router(case_router)
