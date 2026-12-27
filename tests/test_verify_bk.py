import json

from src.pipeline.verify_bk import PARENT_SAYS_NO, SUBSIDIARY, looks_subsidiary_only


def test_parent_says_it_did_not_file():
    for t in ["Importantly, Kartoon Studios, Inc. is not a party to these proceedings.",
              "Though Town Sports International Holdings, Inc. (the “Registrant”) is not a Debtor and has not filed a petition",
              "The Company itself has not filed for Bankruptcy protection in any jurisdiction.",
              "Neither the Company nor any other subsidiary of the Company besides the Debtor has filed a petition"]:
        assert PARENT_SAYS_NO.search(t), t


def test_real_bankruptcies_are_kept():
    for t in ["The Company’s operating entities, including Ditech Financial LLC, are not party to the Chapter 11 Case",
              "On December 9, 2026, LiveWire Group, Inc. (the “Company”) and its subsidiaries filed voluntary petitions",
              "The Voluntary Petition did not include the Company’s operating subsidiaries."]:
        assert not PARENT_SAYS_NO.search(t), t


def test_subsidiary_only_filings_are_sent_for_review():
    sub = ("Item 1.03 Bankruptcy or Receivership. On May 30, 2023, Wejo Limited, a wholly-owned subsidiary of Wejo Group Limited "
           "(the “Company”), filed a notice of intention to appoint an administrator")
    both = "Item 1.03 Bankruptcy. The Company and SoPa, a wholly-owned subsidiary of the Company, filed voluntary petitions"
    assert looks_subsidiary_only(sub) and not looks_subsidiary_only(both)


def test_reviewed_list_is_well_formed():
    d = json.loads(SUBSIDIARY.read_text())
    assert len(d) >= 25 and all(len(a.split("/")[0]) == 20 and ": " in why for a, why in d.items())
