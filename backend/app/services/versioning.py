from app.models.report import ReportDefinition, ReportTemplateVersion


def snapshot_of(report: ReportDefinition, author_id: int | None) -> ReportTemplateVersion:
    """Immutable copy of everything that determines a report's output."""
    return ReportTemplateVersion(
        report_id=report.id,
        version=report.current_version,
        connection_id=report.connection_id,
        sql_query=report.sql_query,
        parameters_schema=report.parameters_schema,
        template_config=report.template_config,
        validation_rules=report.validation_rules,
        created_by_id=author_id,
    )
