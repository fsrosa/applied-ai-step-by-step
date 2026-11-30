# Attribution: BioASQ Task 11b (rag-mini-bioasq subset)

This fixture is a 10-question slice of the Hugging Face dataset
[`enelpol/rag-mini-bioasq`](https://huggingface.co/datasets/enelpol/rag-mini-bioasq)
(revision `8a845907dc1cff31d42fa6f7bb9c6eef5f3ae6f6`), itself derived from
`rag-datasets/rag-mini-bioasq` and BioASQ Task 11b training data
(http://participants-area.bioasq.org/Tasks/11b/trainingDataset/).

- **License:** CC-BY-2.5 (Hugging Face card metadata `license: cc-by-2.5`)
- **Contents:** `questions.parquet` (10 questions with reference answers and relevant PMIDs)
  and `passages.parquet` (the PubMed abstracts those questions judge relevant).
- **Redistributable:** yes, with attribution.

Used only for offline unit tests of the `rag-hybrid-rerank` lesson.
