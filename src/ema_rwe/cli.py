import argparse
import asyncio
import json
import logging
from pathlib import Path
from typing import get_args

from pydantic import ValidationError

from .catalogue_update import FAILED, update_catalogue
from .config import Settings
from .domain import AnalogousTerm, CodeCandidate, Extraction, ProtocolAnswer, RWEError, SourcePreference
from .evidence import ITEM_KINDS
from .ranking import ScreeningBlock
from .selection import SearchFilters, SourceType
from .service import Service, source_type_from_filename
from .storage import Repository, import_csv


def code_argument(value):
    try:
        system, code = value.rsplit(":", 1)
        return CodeCandidate(system=system.strip(), code=code.strip())
    except (ValueError, ValidationError) as exc:
        raise argparse.ArgumentTypeError("Expected SYSTEM:CODE, e.g. ICD-10:J84.9") from exc


def analogous_argument(value):
    try:
        term, relation = value.rsplit(":", 1)
        return AnalogousTerm(term=term.strip(), relation=relation.strip())
    except (ValueError, ValidationError) as exc:
        raise argparse.ArgumentTypeError(
            "Expected TERM:RELATION (broader/sibling/associated), e.g. renal impairment:broader"
        ) from exc


def parser():
    p = argparse.ArgumentParser(description="EMA non-interventional protocol search")
    commands = p.add_subparsers(dest="command", required=True)
    drugs = commands.add_parser("refresh-drugs")
    drugs.add_argument("--force", action="store_true")
    imp = commands.add_parser(
        "import-csv",
        help="Import one Studies export; a <date>_<claims|ehr|registry>_export-data.csv name tags its studies",
    )
    imp.add_argument("input", type=Path)
    imp.add_argument("--column-map", type=Path, help="JSON mapping: internal field to exact CSV header")
    inbox = commands.add_parser("import-download")
    inbox.add_argument("filename")
    inbox.add_argument("--column-map", type=Path)
    commands.add_parser("import-all", help="Import every CSV under studies/ then source_type/")
    backfill = commands.add_parser(
        "backfill-protocols",
        help="Fill medicines of studies whose export lists none: from their text, then their protocols",
    )
    backfill.add_argument("--interval", type=float, default=60.0, help="Seconds between studies (default 60)")
    backfill.add_argument("--limit", type=int, help="At most this many protocols in this run")
    backfill.add_argument("--no-download", action="store_true", help="Only the text step; no network")
    backfill.add_argument(
        "--reextract",
        action="store_true",
        help="Read the PASS tables of protocols already kept again (no network)",
    )
    prefetch = commands.add_parser(
        "prefetch-protocols",
        help="Fetch and keep the latest protocol of every study of one source type (resumable; spec v1.31)",
    )
    prefetch.add_argument("--source-type", required=True, choices=("claims", "ehr", "registry"))
    prefetch.add_argument("--interval", type=float, default=30.0, help="Seconds between studies (default 30)")
    prefetch.add_argument("--limit", type=int, help="At most this many studies in this run")
    facts = commands.add_parser("facts", help="Saved facts of studies, one row per fact (no network)")
    site = commands.add_parser(
        "facts-site", help="Write the facts of `facts` as one self-contained, read-only HTML page"
    )
    for cmd in (facts, site):
        cmd.add_argument("--study-id", action="append", dest="study_ids")
        cmd.add_argument("--item-kind", action="append", dest="item_kinds", choices=ITEM_KINDS)
        cmd.add_argument(
            "--source-type",
            action="append",
            dest="source_types",
            choices=get_args(SourceType),
            help="Catalogue source type; ignored with --study-id",
        )
        cmd.add_argument(
            "--text", help="Case-insensitive part of a value or quote (distributed facts: value only)"
        )
    facts.add_argument("--limit", type=int, default=200, help="At most this many facts (1 to 1000)")
    site.add_argument("--limit", type=int, help="At most this many facts (default: all)")
    site.add_argument("--output", type=Path, required=True, help="HTML file to write")
    export = commands.add_parser(
        "export-facts",
        help="Write distributed facts (positions, no quotes) from local analyses and PDFs into a database",
    )
    export.add_argument("--output", type=Path, required=True, help="Database to write prebuilt_facts into")
    export.add_argument(
        "--source-type",
        choices=get_args(SourceType),
        help="Only studies of this catalogue source type (default: every analysed study)",
    )
    merge = commands.add_parser(
        "merge-observations", help="Add another database's protocol observations (e.g. a backfill run) here"
    )
    merge.add_argument("source", help="Path of the database whose observations are added")
    commands.add_parser("catalogue-status")
    update = commands.add_parser(
        "update-catalogue",
        help="Take the newest catalogue snapshot published on GitHub (analyses, answers and PDFs are kept)",
    )
    update.add_argument(
        "--check", action="store_true", help="Only report whether a newer (or rebuilt) snapshot exists"
    )
    update.add_argument("--file", type=Path, help="A downloaded ema-catalogue-<date>.sqlite3.gz (no request)")
    update.add_argument("--manifest", type=Path, help="The manifest.json published with --file")
    search = commands.add_parser("search")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=5)
    search.add_argument(
        "--darwin-only", action="store_true", help="Only DARWIN EU studies (MCP darwin_only)."
    )
    # Kept so older scripts still run: every study is searched by default, as in MCP.
    search.add_argument("--all-studies", action="store_true", help=argparse.SUPPRESS)
    search.add_argument("--status", action="append")
    search.add_argument("--analyzed-only", action="store_true")
    search.add_argument("--synonym", action="append")
    search.add_argument("--code", action="append", type=code_argument)
    compare = commands.add_parser("compare")
    compare.add_argument("question")
    compare.add_argument("--query", action="append", default=[])
    compare.add_argument("--category-term", action="append", help="Umbrella term ranked below specific ones")
    compare.add_argument(
        "--blocks",
        type=Path,
        help="JSON file: list of {role, queries, category_terms}, AND-ed (replaces --query)",
    )
    compare.add_argument("--check-protocols", type=int, default=0, help="Check Study documents of the top N")
    compare.add_argument("--darwin-only", action="store_true")
    compare.add_argument("--synonym", action="append")
    compare.add_argument("--code", action="append", type=code_argument)
    compare.add_argument(
        "--prefer-source-type",
        action="append",
        default=[],
        choices=["claims", "registry", "ehr", "drug_dispensing_prescription", "other"],
    )
    compare.add_argument(
        "--source-role", default="any", choices=["any", "cohort", "outcome", "exposure", "covariate", "other"]
    )
    compare.add_argument("--source-mode", default="prefer", choices=["prefer", "only"])
    search.add_argument("--detail", choices=["compact", "full"], default="compact")
    compare.add_argument("--study-id", action="append", dest="study_ids", help="Explicit candidate choice")
    for cmd in (search, compare):
        cmd.add_argument(
            "--match-scope",
            choices=["concept", "analogous"],
            default="concept",
            help="analogous searches only clinically analogous concepts (the zero-hit fallback).",
        )
        cmd.add_argument("--analogous", action="append", type=analogous_argument, help="TERM:RELATION")
        cmd.add_argument(
            "--role",
            choices=["any", "outcome", "condition", "exposure"],
            default="any",
            help="search: restrict matching to this role's catalogue columns (plus title); "
            "compare: rank matches in those columns first (every column is searched).",
        )
        cmd.add_argument("--country", action="append", default=[])
        cmd.add_argument(
            "--source-type",
            action="append",
            choices=["claims", "ehr", "registry", "others"],
            default=[],
            help="Catalogue narrowing by tagged source type; --prefer-source-type ranks PDF evidence.",
        )
        cmd.add_argument(
            "--study-design",
            action="append",
            choices=["case-control", "cohort", "cross-sectional", "ecological", "self-controlled"],
            default=[],
        )
    comparison = commands.add_parser("comparison")
    comparison.add_argument("comparison_id")
    comparison.add_argument(
        "--study-id", action="append", help="User-selected eligible IDs after completed screening."
    )
    comparison.add_argument("--detail", choices=["compact", "full"], default="compact")
    plan = commands.add_parser("plan-search")
    plan.add_argument("question")
    plan.add_argument("--llm", action="store_true")
    local = commands.add_parser("local-protocols")
    local.add_argument("study_id")
    outline = commands.add_parser("outline")
    outline.add_argument("protocol_id")
    outline.add_argument("--offset", type=int, default=0)
    outline.add_argument("--limit", type=int, default=100)
    outline.add_argument("--detail", choices=["compact", "full"], default="compact")
    find = commands.add_parser("pdf-search")
    find.add_argument("protocol_id")
    find.add_argument("query")
    find.add_argument("--synonym", action="append")
    find.add_argument("--code", action="append", type=code_argument)
    find.add_argument("--limit", type=int, default=10)
    find.add_argument("--max-chars", type=int)
    read = commands.add_parser("pdf-read")
    read.add_argument("protocol_id")
    read.add_argument("--section-id")
    read.add_argument("--start-page", type=int, default=1)
    read.add_argument("--end-page", type=int)
    read.add_argument("--offset", type=int, default=0)
    read.add_argument("--max-chars", type=int, default=12000)
    ask = commands.add_parser("ask")
    ask.add_argument("protocol_id")
    ask.add_argument("question")
    ask.add_argument("--force", action="store_true")
    for name in ("study", "protocol", "analyze"):
        cmd = commands.add_parser(name)
        cmd.add_argument("study_id")
        cmd.add_argument(
            "--refresh",
            action="store_true",
            help=(
                "Re-fetch the protocol and discard the cached analysis; at --offset 0 also the unfinished "
                "batches and their answers (never to resume)"
            )
            if name == "analyze"
            else None,
        )
        if name == "protocol":
            cmd.add_argument("--version", default="latest")
            cmd.add_argument("--no-download", action="store_true")
        if name == "analyze":
            cmd.add_argument("--offset", type=int, default=0)
            cmd.add_argument("--max-chars", type=int, default=30000)
            cmd.add_argument("--detail", choices=["summary", "full"], default="summary")
            cmd.add_argument("--question", help="Also answer this question while reading (one pass)")
    submit = commands.add_parser("cache-analysis")
    submit.add_argument("study_id")
    submit.add_argument("fingerprint")
    submit.add_argument("input", type=Path)
    submit.add_argument("--coverage-complete", action="store_true")
    submit.add_argument("--batch-offset", type=int, help="Save one batch read at this offset (resumable).")
    submit.add_argument(
        "--reading", help="source.reading from analyze, even '' (required for a non-English protocol)"
    )
    submit.add_argument("--answer", type=Path, help="ProtocolAnswer JSON of this batch (analyze --question)")
    submit.add_argument(
        "--question",
        help="The question --answer answers: the same string, character for character, with every batch and "
        "with --coverage-complete",
    )
    answer = commands.add_parser(
        "cache-answer", help="Save a question-specific answer (answer to ask status=needs_client_exploration)"
    )
    answer.add_argument("protocol_id")
    answer.add_argument("question")
    answer.add_argument("input", type=Path, help="ProtocolAnswer JSON with verbatim quotes and pages")
    answer.add_argument("--reading", help="reading from ask, even '' (required for a non-English protocol)")
    headings = commands.add_parser(
        "cache-headings",
        help="Save English translations of a non-English protocol's headings "
        "(answer to analyze status=needs_heading_translation)",
    )
    headings.add_argument("protocol_id")
    headings.add_argument(
        "input", type=Path, help='JSON object {"heading": "English"}; {} to read untranslated'
    )
    commands.add_parser("cleanup-cache")
    return p


async def run(args):
    settings = Settings()
    if args.command == "import-csv":
        mapping = json.loads(args.column_map.read_text(encoding="utf-8")) if args.column_map else None
        # The file name's type tags the studies, as import_catalogue_csv and import-all do (catalogue_status
        # reads the same name, so an untagged typed import would be reported as imported).
        source_type = source_type_from_filename(args.input.name)
        return import_csv(Repository(settings.db_path), args.input, mapping, source_type)
    service = Service(settings)
    try:
        filters = (
            SearchFilters(
                countries=args.country, data_source_types=args.source_type, study_designs=args.study_design
            )
            if args.command in {"search", "compare"}
            else None
        )
        match args.command:
            case "refresh-drugs":
                return await service.refresh_drug_dictionary(args.force)
            case "catalogue-status":
                return service.catalogue_status()
            case "update-catalogue":
                result = await asyncio.to_thread(
                    update_catalogue,
                    service.settings,
                    apply=not args.check,
                    archive=args.file,
                    manifest=args.manifest,
                )
                if result["result"] in FAILED:
                    raise RWEError("CATALOGUE_UPDATE_FAILED", f"{result['result']}: {result.get('reason')}")
                return result
            case "import-download":
                mapping = json.loads(args.column_map.read_text(encoding="utf-8")) if args.column_map else None
                return service.import_catalogue_csv(args.filename, mapping)
            case "import-all":
                # These two commands build the bundled database: end them with a compacted file.
                return {"imports": service.import_all(), "vacuum": service.repo.vacuum()}
            case "merge-observations":
                from .storage import merge_bundle_observations

                return {
                    "changed": merge_bundle_observations(
                        Path(args.source), service.settings.db_path, strict=True
                    ),
                    "vacuum": service.repo.vacuum(),
                }
            case "prefetch-protocols":
                return await service.prefetch_protocols(
                    source_type=args.source_type, interval=args.interval, limit=args.limit
                )
            case "facts" | "facts-site":
                wanted = {
                    "study_ids": args.study_ids,
                    "item_kinds": args.item_kinds,
                    "source_types": args.source_types,
                    "text": args.text,
                    "limit": args.limit,
                }
                if args.command == "facts":
                    return service.find_facts(**wanted)
                return service.write_facts_site(args.output, **wanted)
            case "export-facts":
                return service.export_facts(args.output, args.source_type)
            case "backfill-protocols":
                return await service.backfill_protocols(
                    interval=args.interval,
                    limit=args.limit,
                    download=not args.no_download,
                    reextract=args.reextract,
                )
            case "search":
                return service.search_studies(
                    query=args.query,
                    limit=args.limit,
                    darwin_only=args.darwin_only,
                    status=args.status,
                    analyzed_only=args.analyzed_only,
                    synonyms=args.synonym,
                    codes=args.code,
                    filters=filters,
                    role=args.role,
                    detail=args.detail,
                    match_scope=args.match_scope,
                    analogous=args.analogous,
                )
            case "compare":
                if (
                    args.source_role != "any" or args.source_mode != "prefer"
                ) and not args.prefer_source_type:
                    raise RWEError(
                        "INVALID_INPUT", "--source-role/--source-mode requires --prefer-source-type."
                    )
                return await service.compare_protocols(
                    question=args.question,
                    queries=args.query,
                    filters=filters,
                    darwin_only=args.darwin_only,
                    synonyms=args.synonym,
                    codes=args.code,
                    source_preference=SourcePreference(
                        types=args.prefer_source_type, role=args.source_role, mode=args.source_mode
                    )
                    if args.prefer_source_type
                    else None,
                    role=args.role,
                    study_ids=args.study_ids,
                    match_scope=args.match_scope,
                    analogous=args.analogous,
                    category_terms=args.category_term,
                    blocks=[
                        ScreeningBlock.model_validate(b)
                        for b in json.loads(args.blocks.read_text(encoding="utf-8"))
                    ]
                    if args.blocks
                    else None,
                    check_protocols=args.check_protocols,
                )
            case "comparison":
                return await service.get_protocol_comparison(
                    comparison_id=args.comparison_id, selected_study_ids=args.study_id, detail=args.detail
                )
            case "plan-search":
                return await service.plan_study_search(args.question, args.llm)
            case "local-protocols":
                return await service.list_local_protocols(args.study_id)
            case "outline":
                return await service.get_protocol_outline(
                    protocol_id=args.protocol_id, offset=args.offset, limit=args.limit, detail=args.detail
                )
            case "pdf-search":
                return await service.search_protocol_text(
                    protocol_id=args.protocol_id,
                    query=args.query,
                    limit=args.limit,
                    synonyms=args.synonym,
                    codes=args.code,
                    max_chars=args.max_chars,
                )
            case "pdf-read":
                return await service.read_protocol_text(
                    protocol_id=args.protocol_id,
                    section_id=args.section_id,
                    start_page=args.start_page,
                    end_page=args.end_page,
                    offset=args.offset,
                    max_chars=args.max_chars,
                )
            case "ask":
                # One process per call: wait for the provider instead of returning status=answering.
                return await service.research_protocol(
                    protocol_id=args.protocol_id, question=args.question, force=args.force, poll=False
                )
            case "study":
                return (await service.get_study(args.study_id, args.refresh)).model_dump()
            case "protocol":
                return await service.get_protocol(
                    study_id=args.study_id,
                    version=args.version,
                    download=not args.no_download,
                    refresh=args.refresh,
                )
            case "analyze":
                return await service.analyze_protocol(
                    study_id=args.study_id,
                    force_refresh=args.refresh,
                    offset=args.offset,
                    max_chars=args.max_chars,
                    detail=args.detail,
                    question=args.question,
                    # One process per call: wait for the provider instead of returning status=extracting.
                    poll=False,
                )
            case "cache-analysis":
                analysis = Extraction.model_validate_json(args.input.read_text(encoding="utf-8"))
                answer = (
                    ProtocolAnswer.model_validate_json(args.answer.read_text(encoding="utf-8"))
                    if args.answer
                    else None
                )
                return await service.cache_protocol_analysis(
                    study_id=args.study_id,
                    fingerprint=args.fingerprint,
                    analysis=analysis,
                    coverage_complete=args.coverage_complete,
                    batch_offset=args.batch_offset,
                    reading=args.reading,
                    answer=answer,
                    question=args.question,
                )
            case "cache-answer":
                answer = ProtocolAnswer.model_validate_json(args.input.read_text(encoding="utf-8"))
                return await service.cache_protocol_answer(
                    protocol_id=args.protocol_id, question=args.question, answer=answer, reading=args.reading
                )
            case "cache-headings":
                translations = json.loads(args.input.read_text(encoding="utf-8"))
                if not isinstance(translations, dict):
                    raise RWEError(
                        "INVALID_INPUT", "Heading translations must be a JSON object {heading: English}."
                    )
                return await service.cache_heading_translations(args.protocol_id, translations)
            case "cleanup-cache":
                return {"removed": service.client.cleanup()}
    finally:
        await service.close()


def main():
    args = parser().parse_args()
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(message)s")
    try:
        result = asyncio.run(run(args))
        print(json.dumps(result, ensure_ascii=False, indent=2))
    except RWEError as exc:
        print(json.dumps(exc.as_dict(), ensure_ascii=False))
        raise SystemExit(1)
    except (OSError, ValidationError, ValueError) as exc:
        print(json.dumps({"error": {"code": "INVALID_INPUT", "message": str(exc)}}))
        raise SystemExit(1)


if __name__ == "__main__":
    main()
