# -*- coding: utf-8 -*-
"""Gradio front end: paste Python decisions, get MC/DC test cases.

    pip install -e ".[ui]"
    mcdc-ui                      # or: python -m mcdc_testcase.app

The input holds one decision per line (blank lines and ``#`` comments
are ignored), e.g. ``examples/examples.txt``. Extracting the decisions
of ``if``/``while`` statements from whole functions is not done yet.

Gradio is only imported inside :func:`build_demo`, so
:func:`generate_report` can be used and tested without it.
"""
import tempfile
from pathlib import Path

from mcdc_testcase.checker import check_mcdc
from mcdc_testcase.generator.generator import solve
from mcdc_testcase.parser.python_ast import UnsupportedExpression, parse_decision


def split_decisions(text):
    # type: (str) -> list
    # [(lineno, expression), ...]
    decisions = []
    for lineno, line in enumerate(text.splitlines(), start=1):
        stripped = line.strip()
        if stripped and not stripped.startswith("#"):
            decisions.append((lineno, stripped))
    return decisions


def generate_report(text):
    # type: (str) -> str
    sections = [_report_one(lineno, expression) for lineno, expression in split_decisions(text)]
    return "\n\n".join(sections) if sections else "No decisions found."


def _report_one(lineno, expression):
    # type: (int, str) -> str
    lines = ["Line {0}: {1}".format(lineno, expression)]
    try:
        decision = parse_decision(expression, lineno=lineno)
        result = solve(decision)
    except SyntaxError as error:
        return "\n".join(lines + ["  Error: not a valid Python expression ({0})".format(error.msg)])
    except (UnsupportedExpression, ValueError) as error:
        return "\n".join(lines + ["  Error: {0}".format(error)])

    lines.append("  Conditions:")
    for atom in decision.atoms:
        lines.append("    {0}  {1}".format(atom.name, atom.text))
    lines.append("  Variables: " + ", ".join(
        "{0}: {1}".format(name, typ) for name, typ in decision.variables.items()))

    if result.impossible:
        lines.append("  Impossible combinations (taken into account):")
        lines += ["    " + text for text in result.impossible]

    if result.tests:
        lines.append("  Test cases:")
        for i, (test, expected) in enumerate(zip(result.tests, result.expected), start=1):
            inputs = ", ".join("{0}={1}".format(name, value) for name, value in test.items())
            lines.append("    T{0}: {1}  ->  {2}".format(i, inputs, expected))
    else:
        lines.append("  No test suite: no condition can be shown independently.")

    lines.append("  Independence pairs:")
    for atom in decision.atoms:
        pair = result.pairs.get(atom.name)
        if pair:
            shown = "T{0} / T{1}".format(pair[0] + 1, pair[1] + 1)
        else:
            shown = "none, untestable: " + result.untestable.get(atom.name, "no pair found")
        lines.append("    {0}  {1}: {2}".format(atom.name, atom.text, shown))

    check = check_mcdc(decision, result.tests)
    covered = sum(pair is not None for pair in check["conditions"].values())
    testable = len(decision.atoms) - len(result.untestable)
    verdict = "satisfied" if covered == testable else "NOT satisfied"
    summary = "{0} of {1} conditions covered".format(covered, len(decision.atoms))
    if result.untestable:
        summary += ", {0} untestable".format(len(result.untestable))
    lines.append("  MC/DC check: {0} ({1})".format(verdict, summary))
    return "\n".join(lines)


def build_demo():
    import gradio as gr

    def load_file(file_path):
        # type: (str) -> str
        return Path(file_path).read_text(encoding="utf-8")

    def process(source):
        # type: (str) -> tuple
        if not source or not source.strip():
            raise gr.Error("Please provide at least one Python decision.")
        report = generate_report(source)
        with tempfile.NamedTemporaryFile(mode="w", suffix=".txt", prefix="testcases_",
                                         delete=False, encoding="utf-8") as file:
            file.write(report)
        return report, file.name

    with gr.Blocks(title="MC/DC Test Case Generator") as demo:
        gr.Markdown("# MC/DC Test Case Generator")
        gr.Markdown("Write one Python decision per line, e.g. `n < 10 and not flag`, "
                    "or upload a file.")

        with gr.Row():
            with gr.Column():
                source = gr.Code(label="Decisions", language="python", lines=18)
                upload = gr.File(label="Or upload a file", file_types=[".py", ".txt"],
                                 type="filepath")
                generate_btn = gr.Button("Generate test cases", variant="primary")

            with gr.Column():
                output = gr.Textbox(label="Generated test cases", lines=18, buttons=["copy"])
                download = gr.DownloadButton(label="Download .txt", variant="secondary")

        upload.upload(fn=load_file, inputs=upload, outputs=source)
        generate_btn.click(fn=process, inputs=source, outputs=[output, download])

    return demo


def main():
    build_demo().launch(inbrowser=True)


if __name__ == "__main__":
    main()
