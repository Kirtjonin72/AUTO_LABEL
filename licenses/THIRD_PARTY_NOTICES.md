# Third-Party Notices — AUTOLABEL

AUTOLABEL includes open-source software and machine learning models from third parties.
By using this application you also agree to the terms of the bundled model licenses below.

## Meta SAM 3.1 (segmentation)

- **Model:** SAM 3.1 (`sam3.1_multiplex.pt`)
- **Copyright:** Meta Platforms, Inc.
- **License:** [SAM License](SAM-LICENSE.txt)
- **Use:** Text and point prompting for instance, semantic, and panoptic segmentation.
- **Redistribution:** If SAM 3.1 weights are bundled with this app, a copy of the SAM License is included.
- **Restrictions:** No military/warfare use; comply with export control and sanctions laws.

Full license text: see `SAM-LICENSE.txt` in this folder.

## Meta SAM 2.1 (segmentation)

- **Models:** SAM 2.1 Hiera (Tiny, Small, Base+, Large)
- **Copyright:** Meta Platforms, Inc. and affiliates
- **License:** [Apache License 2.0](https://www.apache.org/licenses/LICENSE-2.0)
- **Use:** Box and point prompting; automatic mask generation with Florence-2.
- **Checkpoints:** Downloaded from Meta public URLs on first use, or bundled by the distributor.

## Microsoft Florence-2 (detection / filtering)

- **Models:** Florence-2 Base, Florence-2 Large (Hugging Face community ports)
- **License:** Check the specific model card on Hugging Face for the checkpoint you use.
- **Use:** Phrase grounding, VQA filtering, and open-vocabulary detection.

## Other dependencies

Python and Flutter dependencies are listed in `backend/requirements.txt` and `frontend/pubspec.yaml`.
Refer to each package’s license on [pub.dev](https://pub.dev) or [PyPI](https://pypi.org).

---

**Disclaimer:** This notice is for attribution and transparency. It is not legal advice.
If you redistribute AUTOLABEL, ensure all bundled model weights ship with their applicable licenses.
