"""Short-lived, fixed text-only renderer; stdin public JSON, stdout PDF only."""
from __future__ import annotations
import io
import json
from pathlib import Path
import sys
from xml.sax.saxutils import escape


def render(document: dict) -> bytes:
    import reportlab
    from reportlab.lib import colors
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    from reportlab.platypus import SimpleDocTemplate, Paragraph, Flowable, Spacer
    from app.investigations.exports import blocks, MAX_OUTPUT

    directory = Path(reportlab.__file__).parent / 'fonts'
    pdfmetrics.registerFont(TTFont('ExportText', str(directory / 'Vera.ttf')))
    pdfmetrics.registerFont(TTFont('ExportBold', str(directory / 'VeraBd.ttf')))
    supported = set(pdfmetrics.getFont('ExportText').face.charToGlyph) & set(pdfmetrics.getFont('ExportBold').face.charToGlyph)
    # Paragraph normalizes whitespace. Paint JSON directly, one measured
    # baseline per flowable, so page splitting cannot trim string contents.
    class DataLine(Flowable):
        def __init__(self, text, continuation):
            super().__init__()
            self.text, self.continuation = text, continuation
            self.height = 11

        def draw(self):
            self.canv.setFont('ExportText', 8)
            if self.continuation:
                self.canv.setFillColor(colors.HexColor('#266386'))
                self.canv.drawString(-12, 2, '+')
            self.canv.setFillColor(colors.HexColor('#172d45'))
            self.canv.drawString(0, 2, self.text)

    widths = {}
    def measured(char):
        if char not in widths:
            widths[char] = pdfmetrics.stringWidth(char, 'ExportText', 8)
        return widths[char]

    def lines(raw):
        # Data width is 595.28 - two 42pt margins - two 6pt frame paddings.
        # Only indent spaces lie outside strings at the start of a JSON row.
        # A space run that would touch a soft break uses standard JSON escapes
        # so even all-space continuations can be read without guessing widths.
        import re
        line, width, continuation = '', 0, False
        for part in re.findall(r' +|[^ ]', raw):
            if part[0] == ' ' and width + len(part)*measured(' ') + 10 > 498:
                part = r'\u0020' * len(part)
            for char in part:
                advance = measured(char)
                if width + advance > 498:
                    yield DataLine(line, continuation)
                    line, width, continuation = '', 0, True
                line += char
                width += advance
        yield DataLine(line, continuation)

    styles = {
        'title': ParagraphStyle('Title',fontName='ExportBold',fontSize=19,leading=24,spaceAfter=16,textColor=colors.HexColor('#172d45')),
        'heading': ParagraphStyle('Heading',fontName='ExportBold',fontSize=12,leading=16,spaceBefore=14,spaceAfter=8,keepWithNext=True),
        'text': ParagraphStyle('Body',fontName='ExportText',fontSize=9,leading=13,spaceAfter=9,splitLongWords=True),
    }
    story = []
    for kind, value in blocks(document):
        if kind != 'data':
            story.append(Paragraph(escape(value), styles[kind]))
            continue
        # Fallback is encoded inside the JSON string. Existing literal
        # backslashes were doubled by display() before JSON serialization.
        for raw in value.split('\n'):
            literal = ''.join(c if ord(c) in supported and c != '\xa0'
                              else f'\\\\u{{{ord(c):04X}}}' for c in raw)
            for line in lines(literal):
                story.append(line)
                if len(story) > 12000:
                    raise OverflowError('pdf_pages')
        story.append(Spacer(1, 8))
    story.insert(1, Paragraph(
        r'Font coverage notice. Missing glyphs use \u{HEX} after JSON decoding. '
        'Join rows marked + in the left margin to the preceding row without a newline. '
        'Ignore page footers. Markdown retains supported Unicode without PDF wrapping.',
        styles['text']))
    class BoundedBuffer(io.BytesIO):
        def write(self, data):
            if self.tell()+len(data)>MAX_OUTPUT: raise OverflowError('pdf_size')
            return super().write(data)
    output=BoundedBuffer()
    def page(canvas,doc):
        if doc.page>160: raise OverflowError('pdf_pages')
        canvas.saveState(); canvas.setFont('ExportText',8)
        canvas.setFillColor(colors.HexColor('#46566a'))
        canvas.drawString(42,24,'TraceOps | '+document['investigation_id'])
        canvas.drawRightString(553,24,'Page '+str(doc.page)); canvas.restoreState()
    SimpleDocTemplate(output,pagesize=(595.28,841.89),rightMargin=42,leftMargin=42,topMargin=42,bottomMargin=42,
                      title='TraceOps investigation report',author='TraceOps',pageCompression=1).build(story,onFirstPage=page,onLaterPages=page)
    return output.getvalue()


def main():
    # Linux containers enforce CPU/address-space/core/file bounds before loading
    # the renderer. No files are created; no credentials enter this process.
    import resource
    resource.setrlimit(resource.RLIMIT_CPU,(8,8))
    resource.setrlimit(resource.RLIMIT_AS,(256*1024*1024,256*1024*1024))
    resource.setrlimit(resource.RLIMIT_CORE,(0,0))
    resource.setrlimit(resource.RLIMIT_FSIZE,(0,0))
    resource.setrlimit(resource.RLIMIT_NOFILE,(32,32))
    from app.investigations.exports import MAX_INPUT
    data=sys.stdin.buffer.read(MAX_INPUT+1)
    if len(data)>MAX_INPUT: raise OverflowError('input_size')
    # No networking is needed, including DNS and loopback. This is defense in
    # depth, not an OS sandbox or a claim of containment after arbitrary RCE.
    import socket
    def denied(*args,**kwargs): raise PermissionError('renderer_network_disabled')
    socket.socket=denied; socket.create_connection=denied; socket.getaddrinfo=denied
    sys.stdout.buffer.write(render(json.loads(data)))


if __name__=='__main__':
    try: main()
    except OverflowError: raise SystemExit(3) from None
    except Exception: raise SystemExit(2) from None
