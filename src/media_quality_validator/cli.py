"""Command-line interface for the media validator."""

import logging
import sys
from pathlib import Path
from typing import Annotated

import typer
import yaml
from pydantic import ValidationError

from .engine import MediaError, validate
from .models import Profile
from .reporting import render

app = typer.Typer(add_completion=False, no_args_is_help=True)


@app.command()
def main(
    media: Annotated[Path, typer.Argument(help="Media file to inspect.")],
    profile: Annotated[Path, typer.Option(help="YAML profile file.")],
    format: Annotated[str, typer.Option(help="terminal, json, html or markdown")] = "terminal",
    output: Annotated[Path | None, typer.Option(help="Write report to this path.")] = None,
) -> None:
    """Check MEDIA against a YAML profile. Exit 1 on failed checks, 2 on tool/config errors."""
    logging.basicConfig(level=logging.WARNING, format="%(levelname)s event=%(message)s")
    try:
        if format not in {"terminal", "json", "html", "markdown"}:
            raise ValueError("format must be terminal, json, html or markdown")
        config = yaml.safe_load(profile.read_text(encoding="utf-8"))
        if not isinstance(config, dict):
            raise TypeError("Profile must be a YAML mapping")
        result = validate(media, Profile.model_validate(config))
        rendered = render(result, format)
        if output:
            inputs = (media, profile)
            if any(
                output.resolve() == source.resolve()
                or (output.exists() and source.exists() and output.samefile(source))
                for source in inputs
            ):
                raise ValueError("Output must not overwrite the media file or profile")
            output.write_text(rendered + "\n", encoding="utf-8")
        else:
            typer.echo(rendered)
        if result.status == "fail":
            raise typer.Exit(1)
    except (OSError, yaml.YAMLError, ValidationError, MediaError, ValueError, TypeError) as exc:
        typer.echo(f"Error: {exc}", err=True)
        sys.exit(2)
