"""serena-blood: Blood language-server adapter for Serena/SolidLSP."""

from solidlsp.ls_config import ExternalLanguageServerId, FilenameMatcher, LanguageServerRegistry

from serena_blood.language_server import BloodLanguageServer


def register() -> None:
    """Register the Blood language server with SolidLSP's registry.

    Called by entry-point discovery at import time of ``solidlsp`` and explicitly
    by the tests; re-registration of the same key is a no-op.
    """
    try:
        LanguageServerRegistry.get_instance().register(
            ExternalLanguageServerId("blood", FilenameMatcher(".blood"), BloodLanguageServer, priority=2)
        )
    except ValueError as e:
        if "already registered" not in str(e):
            raise


# Register on import so that merely having the package installed (and its entry
# point discovered) is sufficient; entry-point discovery also calls this.
register()
