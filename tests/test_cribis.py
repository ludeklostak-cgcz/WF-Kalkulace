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
  <LegalForm>Společnost s ručením omezeným</LegalForm><DateOfCreation>2008-03-12</DateOfCreation><Semafor>2</Semafor><SemaforGroup>1</SemaforGroup>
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


def _firma(ico="27835511", dic="CZ27835511", lustrovat=False):
    with db.spojeni() as conn:
        fid = conn.execute("INSERT INTO zakaznik (typ, nazev, ico, dic, vytvoril, vlastnik, cribis_lustrovat) VALUES ('firma', "
                           "'Holubec stavby s.r.o.', %s, %s, 'test', 'admin@comfort-group.cz', %s) RETURNING id",
                           (ico, dic, lustrovat)).fetchone()["id"]
        conn.execute("INSERT INTO firma_vztah (firma_id, vztah_id) SELECT %s, id FROM ciselnik_hodnota "
                     "WHERE ciselnik = 'vztah_firmy' AND kod = 'zakaznik'", (fid,))
    return fid


def test_obalka_a_cteni_odpovedi(sluzba):
    v, xml = cribis.lustrace("278 355 11")
    zprava, telo = sluzba["dotazy"][0]
    assert zprava == "CribisGetGlobalReport"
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
    assert '<details class="negativni-info">' in t and "Negativní informace (2)" in t   # zavřená roletka
    assert "02. 05. 2026" in t and "2026-05-02" not in t and "ukončené" in t
    assert 'class="semafor" title="Semafor CRIBIS: žlutý · skupina propojených firem: zelený"' in t
    assert 's-warn sviti' in t
    with db.spojeni() as conn:                                 # starší lustrace bez semaforu ve výsledku → z XML
        conn.execute("UPDATE cribis_lustrace SET vysledek = vysledek - 'semafor' - 'semafor_skupina' WHERE zakaznik_id = %s",
                     (fid,))
    t = admin.get(f"/firmy/{fid}?tab=kredit").text
    assert 'title="Semafor CRIBIS: žlutý · skupina propojených firem: zelený"' in t
    t = admin.get("/nastaveni/cribis?overit=1").text
    assert "Kreditní účet" in t and ">480<" in t and "Holubec stavby" in t and "CPP-TEST" in t
    # chyba (došel kredit) se ukáže v hodinách a zapíše do historie
    sluzba["odpoved"] = MIKRO.format(kod=203, index=0)
    r = admin.post(f"/firmy/{fid}/cribis", follow_redirects=False)
    assert "Nepovedlo" in r.headers["location"]
    with db.spojeni() as conn:
        assert conn.execute("SELECT chyba FROM cribis_lustrace WHERE zakaznik_id = %s ORDER BY id DESC LIMIT 1",
                            (fid,)).fetchone()["chyba"].startswith("plný report: Došel kredit CRIBIS")


def test_bez_napojeni_a_bez_prava(admin, monkeypatch):
    monkeypatch.delenv("CRIBIS_UZIVATEL", raising=False)
    fid = _firma()
    t = admin.get(f"/firmy/{fid}?tab=kredit").text
    assert "Lustrovat v CRIBIS" not in t and "zatím není nastavené" in t
    assert admin.post(f"/firmy/{fid}/cribis", headers={"X-WFK-Fetch": "1"}).status_code == 503
    assert "wfk-cribis-heslo" in admin.get("/nastaveni/cribis").text


def test_automaticka_lustrace(admin, sluzba):
    fid = _firma(lustrovat=True)
    _firma(ico=None, dic="", lustrovat=True)                         # bez IČO se nelustruje
    nezarazena = _firma(ico="25596641", dic="")                      # bez zaškrtnuté Lustrace se nelustruje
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
        assert not conn.execute("SELECT 1 FROM cribis_lustrace WHERE zakaznik_id = %s", (nezarazena,)).fetchone()
    assert z["cribis_rating"] == "B2"


def test_lustruje_se_global_reportem_podle_smlouvy(sluzba):
    v, _ = cribis.lustrace("27835511")
    assert [d[0] for d in sluzba["dotazy"]] == ["CribisGetGlobalReport"]
    assert v["metoda"] == "CribisGetGlobalReport" and v["rating"] == "B2" and v["report"] == "plný report"
    assert "iTradeConsent>false<" in sluzba["dotazy"][0][1]
    sluzba["dotazy"].clear()
    sluzba["podle_metody"] = {"CribisGetGlobalReport": MIKRO.format(kod=203, index=0).replace(
        "<Description>OK</Description>", "<Description>No credit</Description>")}
    with pytest.raises(cribis.ChybaCribis, match="plný report: Došel kredit CRIBIS \\(CRIF: No credit\\)") as e:
        cribis.lustrace("27835511")
    assert "No credit" in e.value.xml


VAZBY = """<?xml version="1.0" encoding="utf-8"?>
<soap:Envelope xmlns:soap="http://schemas.xmlsoap.org/soap/envelope/"><soap:Body>
<CribisGetRelationsReportResponse xmlns="https://ws.urplus.sk"><CribisGetRelationsReportResult>
<Status><Code>101</Code><Description>OK</Description></Status>
<Data><GetGlobalRelationsOutput xmlns="urn:crif-cribiscz-GetGlobalRelations:2013-11-07">
 <RootSubject>100</RootSubject>
 <Relations>
  <Relation><RelationId>1</RelationId><Historic>false</Historic><RelationType>SPOL</RelationType><RelationName>společník</RelationName>
   <StartDate>2008-03-12</StartDate><ParentId>100</ParentId><ChildId>200</ChildId><Direction>prnt</Direction><PercentageOfShares>60</PercentageOfShares></Relation>
  <Relation><RelationId>2</RelationId><Historic>false</Historic><RelationType>JED</RelationType><RelationName>jednatel</RelationName>
   <ParentId>100</ParentId><ChildId>200</ChildId><Direction>prnt</Direction></Relation>
  <Relation><RelationId>3</RelationId><Historic>false</Historic><RelationType>SPOL</RelationType><RelationName>společník</RelationName>
   <ParentId>100</ParentId><ChildId>300</ChildId><Direction>prnt</Direction><PercentageOfShares>40</PercentageOfShares></Relation>
  <Relation><RelationId>4</RelationId><Historic>false</Historic><RelationType>SPOL</RelationType><RelationName>společník</RelationName>
   <ParentId>200</ParentId><ChildId>400</ChildId><Direction>child</Direction><PercentageOfShares>100</PercentageOfShares></Relation>
  <Relation><RelationId>5</RelationId><Historic>true</Historic><RelationType>JED</RelationType><RelationName>jednatel</RelationName>
   <ParentId>100</ParentId><ChildId>500</ChildId><Direction>prnt</Direction></Relation>
 </Relations>
 <Subjects>
  <Subject><EntityId>100</EntityId><Type>CB</Type><Name>Holubec stavby s.r.o.</Name><Ico>27835511</Ico><Semafor>1</Semafor></Subject>
  <Subject><EntityId>200</EntityId><Type>PP</Type><Name>Jan Holubec</Name><BirthYear>1975</BirthYear><Semafor>1</Semafor></Subject>
  <Subject><EntityId>300</EntityId><Type>CB</Type><Name>Holubec Invest a.s.</Name><Ico>12345678</Ico><Semafor>2</Semafor></Subject>
  <Subject><EntityId>400</EntityId><Type>CB</Type><Name>Holubec dřevo s.r.o.</Name><Ico>87654321</Ico><Semafor>3</Semafor>
   <NegativeInfoList><Warning><Code>INS</Code><Text>Insolvence</Text><Historical>false</Historical></Warning>
   <Warning><Code>EX</Code><Text>Exekuce</Text><Historical>true</Historical></Warning></NegativeInfoList></Subject>
  <Subject><EntityId>500</EntityId><Type>PP</Type><Name>Bývalý Jednatel</Name></Subject>
 </Subjects>
 <Info RemainingIcos="2990" ObtainedIcos="10"/>
</GetGlobalRelationsOutput></Data>
</CribisGetRelationsReportResult></CribisGetRelationsReportResponse></soap:Body></soap:Envelope>"""


def test_vazby_cteni_a_rozvrh(sluzba):
    sluzba["podle_metody"] = {"CribisGetRelationsReport": VAZBY}
    v, _ = cribis.vazby("27835511", hloubka=2)
    dotaz = sluzba["dotazy"][0]
    assert dotaz[0] == "CribisGetRelationsReport" and "level>2</" in dotaz[1]
    assert "historical>false<" in dotaz[1] and "lienCreditor>false<" in dotaz[1]
    assert v["koren"] == 100 and len(v["subjekty"]) == 5 and len(v["vazby"]) == 5 and v["zbyva_ico"] == 2990
    jan = next(s for s in v["subjekty"] if s["id"] == 200)
    assert jan["osoba"] and jan["rok_narozeni"] == "1975"
    drevo = next(s for s in v["subjekty"] if s["id"] == 400)
    assert drevo["aktualnich_negativnich"] == 1 and drevo["semafor"] == 3
    r = cribis.rozvrh_vazeb(v, {"87654321": 77})
    assert r["pocet"] == 4 and r["mimo"] == 1                         # historická vazba se nekreslí
    radky = {x["nazev"]: x for x in r["radky"]}
    assert radky["Jan Holubec"]["uroven"] == 1 and radky["Jan Holubec"]["vazba"] == "společník 60 %, jednatel"
    assert radky["Holubec dřevo s.r.o."]["uroven"] == 2 and radky["Holubec dřevo s.r.o."]["negativni"] == ["Insolvence"]
    assert '<a href="/firmy/77">' in r["svg"] and "Bývalý Jednatel" not in r["svg"]
    assert "<script" not in r["svg"]
    with pytest.raises(cribis.ChybaCribis, match="IČO"):
        cribis.vazby("", hloubka=2)


def test_vazby_z_karty_firmy(admin, sluzba):
    sluzba["podle_metody"] = {"CribisGetRelationsReport": VAZBY}
    fid = _firma()
    t = admin.get(f"/firmy/{fid}?tab=kredit").text
    assert "Vazby společností" in t and "Vazby zatím nebyly načteny" in t and "Načíst vazby z CRIBIS" in t
    r = admin.post(f"/firmy/{fid}/cribis/vazby", data={"hloubka": "3"}, follow_redirects=False)
    assert r.status_code == 303 and r.headers["location"].startswith(f"/firmy/{fid}?tab=kredit&vazby=1")
    t = admin.get(f"/firmy/{fid}?tab=kredit&vazby=1").text
    assert 'id="vazby" open' in t and "vazby-svg" in t and "Holubec Invest a.s." in t and "hloubka 3" in t
    sluzba["podle_metody"] = {"CribisGetRelationsReport": VAZBY.replace("<Code>101</Code>", "<Code>203</Code>")}
    r = admin.post(f"/firmy/{fid}/cribis/vazby", data={"hloubka": "2"}, follow_redirects=False)
    assert "Nepovedlo" in r.headers["location"]
    t = admin.get(f"/firmy/{fid}?tab=kredit").text
    assert "diagram vazeb: Došel kredit CRIBIS" in t and "vazby-svg" in t       # starý diagram zůstává
