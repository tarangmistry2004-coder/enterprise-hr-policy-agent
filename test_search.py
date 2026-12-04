from ingest import get_vectorstore

vs =  get_vectorstore()

for q in ["How long is maternity leave?",
          "Can I carry over unused PTO?",
          "Do I need approval before a cashless hospital claim?"]:

    print(f"Q. {q}")
    for h in vs.similarity_search(query=q , k = 3):
        print(f"  - {h.metadata['title']} | {h.metadata.get('h2')} | {h.page_content[:70]!r}")