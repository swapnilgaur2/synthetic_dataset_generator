"""
cli.py
─────────────────────────────────────────────────────────────────────
CONCEPT: Typer CLI — Command Line Interface
─────────────────────────────────────────────────────────────────────
Typer turns Python function arguments into CLI flags automatically.
You write a normal function with typed parameters and decorators,
and Typer handles --help, argument parsing, and type validation.

Example usage after installing:
  python cli.py --n-rows 5000 --seed 99 --no-noise
  python cli.py --n-rows 20000 --formats csv jsonl
  python cli.py --help
─────────────────────────────────────────────────────────────────────
"""

import typer
from typing import List, Optional
from main import generate

app = typer.Typer(
    name="scgen",
    help="Synthetic Supply Chain Incident Dataset Generator",
    add_completion=False,
)


@app.command()
def run(
    n_rows: int = typer.Option(
        20_000, "--n-rows", "-n",
        help="Number of rows to generate"
    ),
    seed: int = typer.Option(
        42, "--seed", "-s",
        help="Random seed for reproducibility"
    ),
    noise: bool = typer.Option(
        True, "--noise/--no-noise",
        help="Apply noise injection to text fields"
    ),
    output_dir: str = typer.Option(
        "output", "--output-dir", "-o",
        help="Directory to save output files"
    ),
    formats: Optional[List[str]] = typer.Option(
        None, "--formats", "-f",
        help="Output formats: csv xlsx jsonl (can specify multiple)"
    ),
):
    if formats is None:
        formats = ["csv", "xlsx", "jsonl"]

    typer.echo(f"Generating {n_rows:,} rows | seed={seed} | noise={noise}")
    typer.echo(f"Formats: {formats} | Output: {output_dir}/")

    df, result = generate(
        n_rows=n_rows,
        seed=seed,
        apply_noise=noise,
        output_dir=output_dir,
        formats=formats,
    )

    if result.passed:
        typer.secho("Validation passed.", fg=typer.colors.GREEN)
    else:
        typer.secho("Validation failed — check errors above.",
                    fg=typer.colors.RED)


if __name__ == "__main__":
    app()