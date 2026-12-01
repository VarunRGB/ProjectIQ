from projectiq_core.c2_summary import summary_v2

def test_summary_exact_and_no_front_matter():
 text='Author Name author@example.org. This is a department of a university with a very long name.\n'
 a=len(text);intro='The primary objective is to develop a visual system that identifies uncommon objects in hand drawn images.\n';text+=intro
 b=len(text);method='The execution involves preprocessing images and training an object detection model with a balanced dataset.\n';text+=method
 c=len(text);res='The experiment evaluated the baseline model and achieved an accuracy of 78% on the validation set.\n';text+=res
 d=len(text);lim='The model failed to identify several uncommon objects because the training set is not representative.\n';text+=lim
 chunks=[(0,a,text[:a],'Front matter'),(a,b,text[a:b],'Introduction'),(b,c,text[b:c],'Methodology'),(c,d,text[c:d],'Results'),(d,len(text),text[d:],'Conclusion')]
 r=summary_v2(text,chunks);assert r and 'example.org' not in str(r)
 assert intro.strip() in r['summary'] and method.strip() in r['summary'] and res.strip() in r['summary']
 assert lim.strip() in r['key_points']

def test_mid_sentence_chunk_rejoined():
 s='The application provides access control for authorized users and records all sensitive actions in the audit log.';i=45
 r=summary_v2(s,[(0,i,s[:i],'Methodology'),(i,len(s),s[i:],'Methodology')]);assert r['summary']==s

def test_ieee_split_heading_bytes(tmp_path):
 import fitz
 from projectiq_ieee.checker import analyze_pdf
 from projectiq_documents.layout import extract_pdf
 d=fitz.open();p=d.new_page()
 p.insert_text((60,70),'I. INTRODUCTION',fontsize=12)
 p.insert_text((60,95),'This study evaluates a reproducible approach using multiple well-defined observations.',fontsize=10)
 p.insert_text((60,120),'II. METHODOLOGY',fontsize=12)
 p.insert_text((60,145),'The method compares two implementations and records the expected and observed outputs.',fontsize=10)
 p.insert_text((60,170),'III. RESULTS',fontsize=12)
 p.insert_text((60,195),'The evaluation records an explicit result for each representative scenario and limitations.',fontsize=10)
 raw=d.tobytes();d.close();assert extract_pdf(raw).page_count==1
 r=analyze_pdf(raw,filename='synthetic.pdf');checks={c['criterion']:c for c in r['checks']}
 assert checks['Numbered main sections']['earned']==6
 assert checks['Introduction section']['earned']==4
