"""CRIBIS Connected: SOAP dotaz, čtení odpovědi (GetGlobalMicroReport, GlobalValidateUser), lustrace z karty firmy,
automatická lustrace z fronty. Služba se nahrazuje (cribis._post) odpověďmi podle XSD z dokumentace CRIF."""
import pytest

from app import cribis, db, pravidla

MIKRO = """<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>
<CribisGetGlobalMicroReportResponse xmlns="https://ws.urplus.sk"><CribisGetGlobalMicroReportResult>
<Status><Code>{kod}</Code><Description>OK</Description></Status>
<Data><GetGlobalMicroReportOutput xmlns="urn:crif-cribiscz-GetGlobalMicroReport:2015-10-21">
<CompanyGlobalMicroReport>
 <CompanyIdentification><Name>Holubec stavby s.r.o.</Name><Ico>27835511</Ico><VATID>CZ27835511</VATID>
  <LegalForm>Společnost s ručením omezeným</LegalForm><DateOfCreation>2008-03-12</DateOfCreation>
  <Address><Street>Hlavní</Street><StreetNumber>12</StreetNumber><Zip>79501</Zip><City>Rýmařov</City></Address>
 </CompanyIdentification>
 <CompanyRatingCalculationResponse><IndexCribisLevel>2</IndexCribisLevel><IndexCribis10Level>{index}</IndexCribis10Level>
  <DateOfLastRequest>2026-12-15</DateOfLastRequest><FinancialSituation>2</FinancialSituation>
  <ProbabilityOfDefault>0.85</ProbabilityOfDefault><ProbabilityUnit>%</ProbabilityUnit>
  <CreditCapacity>1500000</CreditCapacity><CreditCurrency>CZK</CreditCurrency></CompanyRatingCalculationResponse>
 <KeyResultsWarning><ArrayOfWarning>
  <Warning><Code>EX</Code><Text>Exekuce</Text><Historical>false</Historical><Date>2026-05-02</Date><Amount>48200</Amount>
   <Currency>CZK</Currency><FileNumber>120 EX 1234/26</FileNumber><Source>CEE</Source></Warning>
  <Warning><Code>NP</Code><Text>Nespolehlivý plátce DPH</Text><Historical>true</Historical><Date>2019-01-10</Date>
   <EndDate>2019-06-30</EndDate></Warning>
 </ArrayOfWarning></KeyResultsWarning>
 <NovyPrvekKteryNeznáme>x</NovyPrvekKteryNeznáme>
</CompanyGlobalMicroReport></GetGlobalMicroReportOutput></Data>
</CribisGetGlobalMicroReportResult></CribisGetGlobalMicroReportResponse></soap:Body></soap:Envelope>"""

UZIVATEL = """<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>
<CribisGlobalValidateUserResponse xmlns="https://ws.urplus.sk"><CribisGlobalValidateUserResult>
<Status><Code>101</Code><Description>OK</Description></Status>
<Data><GlobalValidateUserOutput xmlns="urn:crif-cribiscz-GlobalValidateUser:2015-10-21">
 <Accounts><Account><AccountTypeId>1</AccountTypeId><AccountType>Kreditní účet</AccountType><ValidFrom>2026-01-01</ValidFrom>
  <Expiration>2027-12-31</Expiration><Remaining>480</Remaining><Obtained>20</Obtained><Unit>kredit</Unit></Account></Accounts>
 <AllowedMethods><Method>GetGlobalMicroReport</Method><Method>GlobalValidateUser</Method></AllowedMethods>
 <Permissions/></GlobalValidateUserOutput></Data>
</CribisGlobalValidateUserResult></CribisGlobalValidateUserResponse></soap:Body></soap:Envelope>"""


@pytest.fixture
def sluzba(monkeypatch):
    monkeypatch.setenv("CRIBIS_UZIVATEL", "CPP-TEST")
    monkeypatch.setenv("CRIBIS_HESLO", "tajne<&>")
    stav = {"dotazy": [], "odpoved": MIKRO.format(kod=101, index=7)}

    def post(zprava, telo):
        stav["dotazy"].append((zprava, telo.decode()))
        if zprava == "CribisGlobalValidateUser":
            return UZIVATEL.encode()
        odp = stav.get("podle_metody", {}).get(zprava, stav["odpoved"])
        return odp.replace("CribisGetGlobalMicroReport", zprava).replace("CompanyGlobalMicroReport",
                                                                         "Company" + zprava[9:]).encode()
    monkeypatch.setattr(cribis, "_post", post)
    return stav


def _firma(ico="27835511", dic="CZ27835511"):
    with db.spojeni() as conn:
        fid = conn.execute("INSERT INTO zakaznik (typ, nazev, ico, dic, vytvoril, vlastnik) VALUES ('firma', "
                           "'Holubec stavby s.r.o.', %s, %s, 'test', 'admin@comfort-group.cz') RETURNING id",
                           (ico, dic)).fetchone()["id"]
        conn.execute("INSERT INTO firma_vztah (firma_id, vztah_id) SELECT %s, id FROM ciselnik_hodnota "
                     "WHERE ciselnik = 'vztah_firmy' AND kod = 'zakaznik'", (fid,))
    return fid


def test_obalka_a_cteni_odpovedi(sluzba):
    v, xml = cribis.lustrace("278 355 11")
    zprava, telo = sluzba["dotazy"][0]
    assert zprava == "CribisGetGlobalMicroReport"
    assert "<ns0:UserName>CPP-TEST</ns0:UserName>" in telo or "UserName>CPP-TEST<" in telo
    assert "tajne&lt;&amp;&gt;" in telo                              # heslo správně escapované
    assert ">27835511<" in telo and 'nil="true"' in telo and ">false<" in telo
    assert v["nazev"] == "Holubec stavby s.r.o." and v["dic"] == "CZ27835511" and v["rating"] == "B2"
    assert v["index10"] == 7 and v["riziko"] == "stredni"            # aktuální exekuce → aspoň střední riziko
    assert v["financni_situace"] == "stabilní" and v["pd"] == 0.85 and v["uverova_kapacita"] == 1500000
    assert v["adresa"] == "Hlavní 12, 79501 Rýmařov" and v["aktualnich_varovani"] == 1
    assert [w["historicke"] for w in v["varovani"]] == [False, True] and "Exekuce" in xml
    assert "Index CRIBIS B2 (nižší riziko)" in cribis.shrnuti(v) and "negativní informace: 1" in cribis.shrnuti(v)


def test_stavy_a_chyby(sluzba, monkeypatch):
    sluzba["odpoved"] = MIKRO.format(kod=103, index=0)
    v, _ = cribis.lustrace("27835511")
    assert v["stav"] == "nenalezeno"
    sluzba["odpoved"] = MIKRO.format(kod=203, index=0)
    with pytest.raises(cribis.ChybaCribis, match="Došel kredit"):
        cribis.lustrace("27835511")
    sluzba["odpoved"] = ('<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body><soap:Fault>'
                         '<faultcode>soap:Client</faultcode><faultstring>Server was unable to read request</faultstring>'
                         '</soap:Fault></soap:Body></soap:Envelope>')
    with pytest.raises(cribis.ChybaCribis, match="unable to read"):
        cribis.lustrace("27835511")
    with pytest.raises(cribis.ChybaCribis, match="IČO"):
        cribis.lustrace("")
    monkeypatch.delenv("CRIBIS_HESLO")
    assert not cribis.zapnuto()
    with pytest.raises(cribis.ChybaCribis, match="není nastavené"):
        cribis.lustrace("27835511")


def test_lustrace_z_karty_firmy(admin, sluzba):
    fid = _firma()
    t = admin.get(f"/firmy/{fid}?tab=kredit").text
    assert "Lustrovat v CRIBIS" in t and 'id="cribis-lustrace"' in t
    r = admin.post(f"/firmy/{fid}/cribis", follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"] == f"/firmy/{fid}?tab=kredit"
    with db.spojeni() as conn:
        z = conn.execute("SELECT * FROM zakaznik WHERE id = %s", (fid,)).fetchone()
        au = conn.execute("SELECT * FROM audit WHERE objekt = 'zakaznik' AND objekt_id = %s ORDER BY id DESC LIMIT 1",
                          (str(fid),)).fetchone()
    assert z["cribis_rating"] == "B2" and z["cribis_index"] == "7" and z["cribis_riziko"] == "stredni"
    assert z["cribis_overeno"] is not None and z["cribis_poznamka"].startswith("CRIBIS: Index CRIBIS B2")
    assert au["nove"]["cribis"] == "lustrace"
    t = admin.get(f"/firmy/{fid}?tab=kredit").text
    assert "Poslední lustrace CRIBIS" in t and "120 EX 1234/26" in t and "Nespolehlivý plátce DPH" in t
    t = admin.get("/nastaveni/cribis?overit=1").text
    assert "Kreditní účet" in t and ">480<" in t and "Holubec stavby" in t and "CPP-TEST" in t
    # chyba (došel kredit) se ukáže v hodinách a zapíše do historie
    sluzba["odpoved"] = MIKRO.format(kod=203, index=0)
    r = admin.post(f"/firmy/{fid}/cribis", follow_redirects=False)
    assert "Nepovedlo" in r.headers["location"]
    with db.spojeni() as conn:
        assert conn.execute("SELECT chyba FROM cribis_lustrace WHERE zakaznik_id = %s ORDER BY id DESC LIMIT 1",
                            (fid,)).fetchone()["chyba"].startswith("zkrácený report: Došel kredit CRIBIS")


def test_bez_napojeni_a_bez_prava(admin, monkeypatch):
    monkeypatch.delenv("CRIBIS_UZIVATEL", raising=False)
    fid = _firma()
    t = admin.get(f"/firmy/{fid}?tab=kredit").text
    assert "Lustrovat v CRIBIS" not in t and "zatím není nastavené" in t
    assert admin.post(f"/firmy/{fid}/cribis", headers={"X-WFK-Fetch": "1"}).status_code == 503
    assert "wfk-cribis-heslo" in admin.get("/nastaveni/cribis").text


def test_automaticka_lustrace(admin, sluzba):
    fid = _firma()
    _firma(ico=None, dic="")                                         # bez IČO se nelustruje
    with db.spojeni() as conn:
        assert cribis.automaticka_kontrola(conn) == 0                 # výchozí: vypnuto
    with db.spojeni() as conn:
        conn.execute("INSERT INTO pravidlo (kod, aktivni, parametry, upraveno, upravil) VALUES ('cribis_kontrola', true, "
                     "%s, now(), 'test') ON CONFLICT (kod) DO UPDATE SET parametry = EXCLUDED.parametry",
                     ('{"interval_dni": 90, "automaticky": true, "max_denne": 5}',))
    pravidla.vymaz_cache()
    with db.spojeni() as conn:
        assert cribis.automaticka_kontrola(conn) == 1
    with db.spojeni() as conn:
        assert cribis.automaticka_kontrola(conn) == 0                 # právě ověřená firma se znovu nelustruje
        z = conn.execute("SELECT cribis_rating FROM zakaznik WHERE id = %s", (fid,)).fetchone()
    assert z["cribis_rating"] == "B2"


def test_bez_kreditu_na_zkraceny_report_zkusi_plny(sluzba):
    sluzba["podle_metody"] = {"CribisGetGlobalMicroReport": MIKRO.format(kod=203, index=0).replace(
        "<Description>OK</Description>", "<Description>No credit for this report</Description>")}
    v, _ = cribis.lustrace("27835511")
    assert [d[0] for d in sluzba["dotazy"]] == ["CribisGetGlobalMicroReport", "CribisGetGlobalReport"]
    assert v["metoda"] == "CribisGetGlobalReport" and v["rating"] == "B2" and v["report"] == "plný report"
    assert "<ns0:iTradeConsent>false" in sluzba["dotazy"][0][1] or "iTradeConsent>false<" in sluzba["dotazy"][0][1]
    # bez kreditu na všechno → hlášení s popisem od CRIF
    sluzba["dotazy"].clear()
    sluzba["podle_metody"] = {m: MIKRO.format(kod=203, index=0).replace("<Description>OK</Description>",
                                                                        "<Description>No credit</Description>")
                              for m in cribis.METODY_LUSTRACE}
    with pytest.raises(cribis.ChybaCribis, match="zkrácený report: Došel kredit CRIBIS.*plný report.*základní"):
        cribis.lustrace("27835511")
    assert len(sluzba["dotazy"]) == 3
