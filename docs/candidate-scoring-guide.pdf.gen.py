"""Generate a polished 'Candidate Scoring Guide' PDF with fpdf2 (core Helvetica, latin-1)."""
from fpdf import FPDF

ACCENT=(59,83,214); ACCENT_SOFT=(236,239,252)
INK=(26,29,36); MUTED=(91,100,114); BORDER=(227,230,235)
GOOD=(21,128,61); GOOD_SOFT=(231,244,236)
WARN=(176,83,9); WARN_SOFT=(251,240,223)
BAD=(200,30,30); BAD_SOFT=(251,233,233)
PLAIN=(91,100,114); PLAIN_SOFT=(240,242,246)

REPL={'\u2014':' - ','\u2013':'-','\u2018':"'","\u2019":"'",'\u201c':'"','\u201d':'"',
      '\u2022':'-','\u2026':'...','\u2192':'->','\u2260':'!=','\u2265':'>='}
def s(t):
    for k,v in REPL.items(): t=t.replace(k,v)
    return t.encode('latin-1','ignore').decode('latin-1')

class PDF(FPDF):
    def footer(self):
        self.set_y(-12); self.set_font('Helvetica','',8); self.set_text_color(*MUTED)
        self.cell(0,8, s("TyHire - candidate scoring, in plain English.   Page %d" % self.page_no()), align='C')

pdf=PDF(format='A4'); pdf.set_auto_page_break(True, margin=15); pdf.set_margins(18,16,18)
pdf.add_page()
W = pdf.w - 36
L = pdf.l_margin

def eyebrow(t):
    pdf.set_font('Helvetica','B',8); pdf.set_text_color(*ACCENT)
    pdf.cell(0,5, s(t.upper())); pdf.ln(6)
def title(t):
    pdf.set_font('Helvetica','B',22); pdf.set_text_color(*INK)
    pdf.multi_cell(W,9, s(t)); pdf.ln(1)
def lede(t):
    pdf.set_font('Helvetica','',11); pdf.set_text_color(*MUTED)
    pdf.multi_cell(W,5.6, s(t)); pdf.ln(2)
def section_label(t):
    pdf.ln(2); pdf.set_font('Helvetica','B',8); pdf.set_text_color(*MUTED)
    pdf.cell(0,5, s(t.upper())); pdf.ln(6)
def score_head(name, when):
    pdf.ln(1); y=pdf.get_y()
    pdf.set_font('Helvetica','B',14); pdf.set_text_color(*INK)
    pdf.cell(0,7, s(name));
    pdf.set_font('Helvetica','',8.5); pdf.set_text_color(*MUTED)
    pdf.cell(0,7, s(when.upper()), align='R'); pdf.ln(8)
def question(t):
    pdf.set_font('Helvetica','B',11); pdf.set_text_color(*ACCENT)
    pdf.multi_cell(W,5.6, s(t)); pdf.ln(0.5)
def body(t, color=MUTED, size=10, bold=False):
    pdf.set_font('Helvetica','B' if bold else '',size); pdf.set_text_color(*color)
    pdf.multi_cell(W,5.1, s(t)); pdf.ln(1)
def sub(t):
    pdf.ln(0.5); pdf.set_font('Helvetica','B',8); pdf.set_text_color(*MUTED)
    pdf.cell(0,5, s(t.upper())); pdf.ln(5.2)
def step(n, head, text):
    pdf.set_font('Helvetica','B',10); pdf.set_text_color(*ACCENT)
    pdf.cell(7,5.1, s("%d." % n))
    pdf.set_text_color(*INK); pdf.multi_cell(W-7,5.1, s(head))
    if text:
        pdf.set_x(L+7); pdf.set_font('Helvetica','',9.5); pdf.set_text_color(*MUTED)
        pdf.multi_cell(W-7,4.8, s(text))
    pdf.ln(1)
def callout(t):
    pdf.ln(1); pdf.set_fill_color(*ACCENT_SOFT); pdf.set_draw_color(*ACCENT)
    pdf.set_line_width(0.4); pdf.set_font('Helvetica','',10.5); pdf.set_text_color(*INK)
    pdf.multi_cell(W,6, s(t), border=1, fill=True, padding=3); pdf.ln(2)
def chips(items):
    pdf.set_font('Helvetica','B',8.5); x=L; y=pdf.get_y(); maxx=L+W
    for label, fill, tc in items:
        ls=s(label); w=pdf.get_string_width(ls)+6
        if x+w>maxx: x=L; y+=7
        pdf.set_xy(x,y); pdf.set_fill_color(*fill); pdf.set_text_color(*tc)
        pdf.cell(w,5.6, ls, fill=True, align='C'); x+=w+3
    pdf.set_xy(L, y+8)
def bullets(items):
    for b, rest in items:
        pdf.set_x(L); pdf.set_font('Helvetica','B',9.7); pdf.set_text_color(*INK)
        pdf.cell(3.5,4.9, s("-"))
        pdf.multi_cell(W-3.5,4.9, s(b))
        if rest:
            pdf.set_x(L+3.5); pdf.set_font('Helvetica','',9.5); pdf.set_text_color(*MUTED)
            pdf.multi_cell(W-3.5,4.7, s(rest))
        pdf.ln(0.8)

# ---- content ----
eyebrow("TyHire  -  For the HR team")
title("How a candidate gets scored")
lede("The scorecard shows four read-outs. Here is what each one means and how it is worked out - in plain terms, no technical background needed.")
callout("THE GOLDEN RULE: the AI never decides. It reads everything, scores it, and points you to what is worth a closer look. YOU make the hiring call. Nothing on this platform ever auto-rejects a candidate.")

section_label("The four read-outs")

# 1 AI Fit
score_head("1.  AI Fit (Resume)", "Before the interview")
question('"Does this CV match the job?"')
body("The AI reads the candidate's resume against the job you set up (its required skills and description) and judges how well they line up. It weighs skills, experience, education and certifications, and applies any hard rules you added (for example a minimum number of years, or an allowed location).")
sub("What you see")
chips([("Fit score out of 100",PLAIN_SOFT,PLAIN),("Approved",GOOD_SOFT,GOOD),("Review",WARN_SOFT,WARN),("Declined",BAD_SOFT,BAD)])
body("Think of it as a fast first filter, so your time goes to the CVs most worth reading.", size=9.5)

# 2 Interview Score
score_head("2.  Interview Score", "After the interview")
question('"How well did they actually answer?"')
body("After the call, the AI works through the transcript in clear steps. One thing worth knowing up front: the AI's job is only to JUDGE each answer - the final number is then worked out by fixed arithmetic. So the same interview always produces the same score, with no mood, luck or guesswork in the final figure.")
sub("How it's worked out, step by step")
step(1,"Pick out the real questions.","It finds each genuine technical question-and-answer and sets aside greetings, logistics and small talk.")
step(2,"Score every answer twice, kept deliberately separate:","Knowledge - is what they said correct and substantial? (ignoring how smoothly it was said).   Articulation - did they explain it clearly? (ignoring whether it was right).")
step(3,"Combine into one score.","Knowledge carries most of the weight; weak wording can only pull the score down a little - so someone who knows their stuff but explains it clumsily isn't sunk by it.")
step(4,"Flag the mismatches and rate its own confidence.","It checks the two scores against each other and judges how far to trust the result.")
sub("The mismatches it watches for")
bullets([('"Knows it, explains it badly"','strong knowledge, weak wording. Don\'t reject unfairly.'),
         ('"Sounds great, says nothing"','smooth but hollow. Don\'t be won over by confidence.'),
         ('"Fell apart when pushed"','fine on the first answer, but knowledge collapsed when the interviewer probed deeper. A classic sign of memorised or borrowed answers.')])
sub("How sure is it?")
body("Every score carries a confidence rating - High, Medium or Low - set by how many questions were answered, how consistent they were, and how clean the recording was. Any flag, or low confidence, turns the recommendation into \"Needs human review.\" And if there was too little real content to judge fairly, it says \"Not scored\" rather than invent a number.")
sub("What you see")
chips([("Score out of 100",PLAIN_SOFT,PLAIN),("Knowledge & Articulation, separately",PLAIN_SOFT,PLAIN),("Confidence: High/Med/Low",PLAIN_SOFT,PLAIN)])
chips([("Advance",GOOD_SOFT,GOOD),("Borderline",WARN_SOFT,WARN),("Below bar",BAD_SOFT,BAD),("Needs human review",PLAIN_SOFT,PLAIN)])

# 3 Cheating Risk
score_head("3.  Cheating Risk", "During the call")
question('"Did the session look honest?"')
body("While the interview runs, the system watches for red flags the webcam and browser can see: switching tabs, a second face or voice appearing, eyes reading something off-screen, screen-sharing stopped partway, and similar. It starts at 0 and climbs as red flags add up. A single glance away is ignored - several things happening together is what matters.")
sub("What you see  -  0 is clean, 100 is many or serious flags")
chips([("Low risk",GOOD_SOFT,GOOD),("Some risk",WARN_SOFT,WARN),("High risk",BAD_SOFT,BAD)])
body('A high score means "a human should review the recording," never an automatic fail.', size=9.5)

# 4 Interviewer Read
score_head("4.  Interviewer Read", "Live - the human")
question('"What did the interviewer think, in the moment?"')
body("This one is NOT AI at all. It is the interviewer's own call, made with a button during the interview, sitting right next to the AI's read so you can compare the two.")
sub("What you see")
chips([("Proceed",GOOD_SOFT,GOOD),("Concern",WARN_SOFT,WARN),("Reject",BAD_SOFT,BAD)])

# closing
section_label("What the scores are - and are not")
bullets([("They are advisory.","A well-informed assistant that read everything and flagged what deserves your attention."),
         ("They are not a pass or fail.","No single number decides anything, and nothing is rejected automatically."),
         ("They save you time.","They point you to the right candidates, and to the moments in a long interview worth replaying."),
         ("The decision stays yours.","Always.")])

out = r"C:\Users\Tychons\AppData\Local\Temp\claude\9af2a6554956c705\3e16e683-a638-4191-9bdf-0f0b83ca06df\scratchpad\TyHire-Candidate-Scoring-Guide.pdf"
pdf.output(out)
print("WROTE", out, "pages:", pdf.page_no())
