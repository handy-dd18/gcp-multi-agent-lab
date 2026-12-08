import sys; sys.path.insert(0,'.')
from expense.rag.documents import load_documents
from expense.rag.chunking import chunk_document
from expense.rag.retriever import LocalRetriever, bigrams
ch=[c for d in load_documents('expense/data/policy_docs') for c in chunk_document(d)]
r=LocalRetriever(ch)
for q,dep in [("タクシーは事前の承認なしで使えますか","sales"),("海外出張でアジアの宿泊費の上限は？","sales"),("役員の出張でグリーン車は使えますか",None)]:
    print(f"Q: {q} (department={dep})")
    for h in r.search(q,department=dep,limit=3):
        print(f"  {h.chunk_id}  score={h.score:.2f}  shared={sorted(bigrams(q)&bigrams(h.text))}")
print("long_rules chunks containing 18,000:")
for c in ch:
    if c.doc_id=='long_rules' and '18,000' in c.text: print(f"  {c.chunk_id}  contains 海外: {'海外' in c.text}")
