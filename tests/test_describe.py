"""describe.py: one description per event, in two lengths, the same every build.

Every text below is one the site was showing on 31 Dec 2026, or the raw field
it was made from.
"""
from niceevents import describe as D
from niceevents import site as S


# ----------------------------------------------------------------- from_html

def test_a_paragraph_is_a_line_and_an_inline_tag_is_nothing():
    raw = "<p><b>Gérard Geist</b>, historien</p><p>L&rsquo;une des spécificités<br/>du comté</p>"
    assert D.from_html(raw) == "Gérard Geist, historien\nL’une des spécificités\ndu comté"


def test_scripts_and_figures_never_reach_the_text():
    raw = "<p>Avant</p><script>var x = '<p>non</p>';</script><figure><img alt='x'></figure><p>Après</p>"
    assert D.from_html(raw) == "Avant\nAprès"


def test_a_bare_less_than_is_not_a_tag():
    assert D.from_html("Entrée < 5 € et <3 pour tous") == "Entrée < 5 € et <3 pour tous"


def test_from_html_stops_at_the_end_of_a_sentence():
    raw = "<p>" + "Une phrase assez longue pour compter. " * 40 + "</p>"
    out = D.from_html(raw, limit=200)
    assert len(out) <= 200 and out.endswith(".")


def test_flat_closes_each_line():
    lines = "A zany comedy by Alil Vardar\nRewritten by Jonathan Zangarelli\nA fine evening."
    assert D.flat(lines) == "A zany comedy by Alil Vardar. Rewritten by Jonathan Zangarelli. A fine evening."


# --------------------------------------------------------------------- clean

def test_emoji_markdown_and_greeting_go():
    raw = ('* **[ Comment venir/ How to join ]** Hi Guys 👋 ! ***"Registration required !"*** '
           "⚡Hôtel Mercure⚡\nCome and practise French with locals on the roof top.")
    out = D.clean(raw, "Language Exchange")
    assert "👋" not in out and "*" not in out and "Hi Guys" not in out and "How to join" not in out
    assert "Come and practise French with locals on the roof top." in out.splitlines()
    # The sentence about signing up is kept, after what the evening is.
    assert out.splitlines()[-1] == '"Registration required !"'


def test_an_arrow_was_a_line_break():
    raw = ("Evènement organisé par l'association Tigre Tango. ====&gt; Cabaret Tango à 18h30 "
           "LIEU : Le Crazy Banthai, 30 rue Droite")
    assert D.clean(raw).splitlines() == [
        "Evènement organisé par l'association Tigre Tango.",
        "Cabaret Tango à 18h30",
        "LIEU : Le Crazy Banthai, 30 rue Droite",
    ]


def test_a_note_to_self_with_a_mobile_number_is_not_published():
    assert D.clean("Mika pote 0686414833") == ""


def test_a_mobile_number_goes_but_the_sentence_stays():
    out = D.clean("Soirée jazz manouche avec le trio de Mika 06 86 41 48 33 au bar.")
    assert "06 86" not in out and out.startswith("Soirée jazz manouche")


def test_a_booking_number_stays(monkeypatch):
    monkeypatch.setattr(D, "PRINT_CONTACTS", True)
    assert D.clean("Réservations au 06 12 34 56 78 ou sur place.") == "Réservations au 06 12 34 56 78 ou sur place."


def test_a_landline_is_never_touched():
    text = "Inscription obligatoire à l’OMNS : 04 89 04 65 03."
    assert D.clean(text) == text


def test_long_links_go_with_the_words_that_pointed_at_them():
    raw = "Venez danser. Plus d'infos : https://www.example.org/agenda/2027/soiree?utm_source=x&id=12"
    assert D.clean(raw) == "Venez danser."


def test_a_short_link_stays_on_the_event_page_and_not_in_the_list():
    raw = "Renseignements et réservation sur www.tigeract.info"
    assert D.clean(raw) == raw
    assert "www." not in D.summary("Cabaret tango avec orchestre. " + raw)


def test_about_the_listing_is_not_about_the_event():
    raw = "Scroll down for English description below!\nSoirée jeux de société au bar."
    assert D.clean(raw) == "Soirée jeux de société au bar."


def test_a_dangling_field_name_goes():
    assert D.clean("Bal folk avec orchestre.\nLIEU\nTARIFS :") == "Bal folk avec orchestre."


def test_the_same_line_twice_is_kept_once():
    raw = "Un conte musical pour les petits.\nUn conte musical pour les petits.\nDès 3 ans."
    assert D.clean(raw).splitlines() == ["Un conte musical pour les petits.", "Dès 3 ans."]


def test_a_teaser_repeated_inside_the_body_gives_way_to_the_body():
    raw = ("Un ballon, un espace à habiter et deux corps.\n"
           "Un ballon, un espace à habiter et deux corps. Peu à peu, un jeu s’installe.")
    assert D.clean(raw) == "Un ballon, un espace à habiter et deux corps. Peu à peu, un jeu s’installe."


def test_a_shouted_line_gets_its_case_back():
    assert D.clean("VENEZ NOMBREUX POUR CETTE GRANDE SOIRÉE") == "Venez nombreux pour cette grande soirée"


def test_licences_in_every_spelling():
    for raw in (
        "MR PRODUCTION Licence: 2-1116934 Nabil vous présente le Tunisien.",
        "Richard Walter productions licence n°R-2022006816 - R2022008495 Nabil vous présente le Tunisien.",
        "AGAPÈ Lic.PLATESV-D-2022-006578 /D-2022-006585 Nabil vous présente le Tunisien.",
    ):
        out = D.clean(raw)
        assert not any(c.isdigit() for c in out), out
        assert out.endswith("Nabil vous présente le Tunisien.")


def test_a_degree_is_not_a_licence():
    text = "Ouvert aux étudiants de Licence 2 et de Master."
    assert D.clean(text) == text


# ------------------------------------------------------- the ticketing feed

def test_words_welded_by_the_feed_come_apart_as_lines():
    raw = ".Texte et mise en scène : Olivier BarouxBenoit et Claire viennent de se rencontrer."
    assert D.clean(raw, "Un Week-end sur Deux", "openagenda", credit=True).splitlines() == [
        "Texte et mise en scène : Olivier Baroux",
        "Benoit et Claire viennent de se rencontrer.",
    ]


def test_names_written_in_one_word_are_left_alone():
    for name in ("YouTube", "McDonald", "PlayStation", "LinkedIn", "MacBook", "iPhone", "DJs", "l'Opéra"):
        text = f"Une soirée avec {name} pour tous les publics."
        assert D.clean(text, "", "openagenda") == text


def test_other_sources_are_never_unwelded():
    text = "La compagnie AlphabetQuand présente son spectacle."
    assert D.clean(text, "", "nice_fr") == text


def test_the_tail_of_a_credit_goes():
    cases = {
        "et Horatio. Murmuration Level 2, c’est la nouvelle version du phénomène.":
            "Murmuration Level 2, c’est la nouvelle version du phénomène.",
        "et Si on chantaitL’icône de la chanson française repart sur les routes.":
            "L’icône de la chanson française repart sur les routes.",
        "TF1 Spectacles et So French Production.Après le lancement de Paris, le spectacle revient.":
            "Après le lancement de Paris, le spectacle revient.",
        "& JBCV Après avoir fait vibrer toute la France, ils reviennent.":
            "Après avoir fait vibrer toute la France, ils reviennent.",
        ", A MON TOUR PROD ET YOUPI AND COLES Ici, il n'y a pas de catégories.":
            "Ici, il n'y a pas de catégories.",
        ", en accord avec Hervé Productions et O&D Productions. C’est le grand retour de Véronic.":
            "C’est le grand retour de Véronic.",
    }
    for raw, want in cases.items():
        assert D.clean(raw, "Un Titre Sans Rapport", "openagenda", credit=True) == want, raw


def test_a_sentence_that_opens_on_et_is_not_a_credit():
    text = "Et si la magie permettait vraiment de réaliser ses rêves ? Donovan en avait deux."
    assert D.clean(text, "Donovan", "openagenda", credit=True) == text


def test_the_description_starts_at_the_shouted_title():
    raw = "et Stéphane Cohen ROMAN DODUIK PREMIÈRE DAME Vous ne l'avez jamais vu comme ça."
    assert D.clean(raw, "Roman Doduik - Première Dame", "openagenda", credit=True) == \
        "Vous ne l'avez jamais vu comme ça."
    raw = "Indifference Cha, Noe Music et Indifference Prod VITAA & SLIMANE Plus d’un million d’albums vendus."
    assert D.clean(raw, "Vitaa & Slimane", "openagenda", credit=True) == "Plus d’un million d’albums vendus."


def test_a_credit_label_is_told_from_keywords_and_from_text():
    for label in (
        "Caramba Spectacles L-D-21-3776/3777",
        "AGAPÈ Lic.PLATESV-D-2022-006578 /D-2022-006585",
        "Gilbert Coullier Productions 3-752486 / 6-752577",
        "MR PRODUCTION Licence: 2-1116934",
        "l'Association Lotus Sacré L R 24 1476",
        "GRUSHA MEDIA GMBH IE-25-12-24-75-011493",
    ):
        assert D.is_credit_label(label), label
    for other in (
        "don du sang, collecte de sang, EFS",
        "Venez donner votre sang de 10h30 à 14h00 au 12 rue Gioffredo, 06000 Nice",
        "Tarif : 12 € - 18 €, gratuit pour les moins de 12 ans, 06300 Nice",
        "",
    ):
        assert not D.is_credit_label(other), other


def test_split_credit_takes_the_label_out_of_a_stored_note():
    note = "20:00 · Caramba Spectacles L-D-21-3776/3777 · et Horatio. Murmuration Level 2."
    assert D.split_credit(note) == ("20:00 · et Horatio. Murmuration Level 2.", True)
    note = "20:00 · don du sang · Venez donner votre sang."
    assert D.split_credit(note) == (note, False)


# ------------------------------------------------------------- title echoes

def test_the_title_is_not_said_again_as_the_first_words():
    cases = [
        ("NAWELL MADANI Entre charge mentale et notoriété, Nawell revient.",
         "Nawell Madani, Nawell Tout Court - Tournée",
         "Entre charge mentale et notoriété, Nawell revient."),
        ("MICHEL FUGAIN C’est l’histoire d’une belle Histoire Il y a des voix qui traversent le temps.",
         "Michel Fugain - C'est L'Histoire d'une Belle Histoire",
         "Il y a des voix qui traversent le temps."),
        ("BADINTER Avocat, professeur, ministre de la Justice, Robert Badinter fut tout cela.",
         "Badinter",
         "Avocat, professeur, ministre de la Justice, Robert Badinter fut tout cela."),
        ("Shen Yun : un voyage unique au cœur de la Chine antique.",
         "Shen Yun",
         "Un voyage unique au cœur de la Chine antique."),
        ("ALEXIS TRAMONI\nLe meilleur et le pire\nDepuis que j’ai commencé l’humour, j’ai rempli des salles.",
         "Alexis Tramoni - Le Meilleur et le Pire",
         "Depuis que j’ai commencé l’humour, j’ai rempli des salles."),
    ]
    for text, title, want in cases:
        assert D.clean(text, title) == want, text


def test_a_sentence_that_starts_with_the_title_keeps_it():
    for text, title in (
        ("Carmen en scène - Le chef-d’œuvre de Bizet s’invite à Nice.", "Carmen"),
        ("Le marché de Noël s'installe sur la place Masséna pour un mois.", "Le Marché de Noël"),
        ("Jazz in the old town with Laurent Crémadeils.", "Jazz"),
    ):
        assert D.clean(text, title) == text


# ------------------------------------------------------------------ summary

def test_the_summary_is_the_first_sentence_that_describes_the_event():
    text = ("Inscription obligatoire à l’OMNS : 04 89 04 65 03. La bibliothèque Louis Nucéra dévoile "
            "ses espaces réaménagés et ses nouveaux équipements : lecture, détente, numérique, jeux, "
            "cinéma et musique. L’occasion de redécouvrir ce lieu culturel niçois.")
    assert D.summary(text) == ("La bibliothèque Louis Nucéra dévoile ses espaces réaménagés et ses "
                               "nouveaux équipements : lecture, détente, numérique, jeux, cinéma et musique.")


def test_booking_text_is_still_better_than_nothing():
    text = "Sur inscription obligatoire au 04 97 07 24 60."
    assert D.summary(text) == text


def test_a_film_credit_line_gives_way_to_the_synopsis():
    text = ("Réalisé par Charles Laughton | The Night of the Hunter | 1955 | 1h33 | États-Unis | VOST.\n"
            "Un pasteur meurtrier découvre en prison l’existence d’un magot caché et se lance à sa recherche.")
    assert D.summary(text).startswith("Un pasteur meurtrier découvre")


def test_a_short_producer_credit_gives_way_but_a_long_sentence_does_not():
    text = "Evènement organisé par l'association Tigre Tango. Cabaret tango avec orchestre et bal."
    assert D.summary(text) == "Cabaret tango avec orchestre et bal."
    long = ("En partenariat avec le Conservatoire de Nice, l'Opéra propose une soirée de musique de "
            "chambre autour de Ravel et de Debussy.")
    assert D.summary(long) == long


def test_a_shouted_heading_is_not_the_summary():
    text = ("PRATIQUES A LA ZONME !!! Retrouvez-nous les 2èmes et 4èmes mardis du mois pour "
            "partager un moment convivial au bar.")
    assert D.summary(text).startswith("Retrouvez-nous les 2èmes et 4èmes mardis")


def test_lines_become_sentences_in_the_summary():
    text = "A zany comedy by Alil Vardar\nRewritten and adapted by Jonathan Zangarelli"
    assert D.summary(text) == "A zany comedy by Alil Vardar. Rewritten and adapted by Jonathan Zangarelli."


def test_the_summary_never_passes_the_limit_and_takes_whole_sentences_first():
    text = "Une première phrase qui dit ce que c'est. " + "Une autre phrase, plus longue, qui continue. " * 6
    out = D.summary(text)
    assert len(out) <= 151 and out.endswith(".") and out.startswith("Une première phrase")


def test_the_summary_has_no_emoji_no_link_no_email():
    text = "Soirée jeux 🎲 au bar, infos sur https://example.org/x ou par mail à contact@example.org."
    out = D.summary(text)
    assert "🎲" not in out and "http" not in out and "@" not in out


def test_initials_do_not_end_a_sentence():
    assert D.sentences("Œuvres de J. S. Bach et de M. Ravel. Entrée libre.") == [
        "Œuvres de J. S. Bach et de M. Ravel.", "Entrée libre."]


def test_same_text_same_result_every_time():
    text = "<p>Hi all 👋!</p><p>Un atelier d'écriture ouvert à tous, débutants bienvenus.</p>"
    runs = {(D.clean(D.from_html(text)), D.summary(D.clean(D.from_html(text)))) for _ in range(5)}
    assert len(runs) == 1


# ----------------------------------------------------------- short and long

def test_a_truncated_copy_is_not_shown_in_front_of_the_whole():
    note = "Un ballon, un espace à habiter, des formes mystérieuses et deux corps"
    full = "Un ballon, un espace à habiter, des formes mystérieuses et deux corps qui cherchent leur place. Peu à peu…"
    assert D.join(note, full) == full


def test_a_separate_blurb_leads_the_long_text():
    note = "Spectacle de marionnettes mêlant voyage, humour et poésie."
    full = "Pizzicato est né d’un œuf tombé du ciel, rattrapé de justesse par Chienpignon."
    assert D.join(note, full) == f"{note}\n{full}"
    assert D.join(note, "") == note and D.join("", full) == full


def test_has_substance():
    assert D.has_substance("Un spectacle de marionnettes pour les tout-petits.")
    assert not D.has_substance("Sur inscription au 04 97 07 24 60.")
    assert not D.has_substance("Théâtre")
    assert not D.has_substance("")


# ---------------------------------------------------------------- _shorten

def test_a_subordinate_clause_is_not_a_stopping_place():
    text = ("Après le succès de son premier spectacle nommé aux Molières du théâtre privé, "
            "l'humoriste belge revient avec un nouveau seul en scène consacré au temps qui passe "
            "et aux petites lâchetés du quotidien")
    out = S._shorten(text, 150)
    assert out.endswith("…")
    assert not out.rstrip("…").endswith("Molières du théâtre privé")


def test_a_main_clause_still_stops_cleanly():
    text = ("Un besoin de tout changer et de se reconstruire loin de la ville et de ses habitudes, "
            "pour retrouver enfin le goût des choses simples et de la lenteur dans un village perché")
    out = S._shorten(text, 150)
    assert not out.endswith("…") and out.endswith("ses habitudes")


# ---- 31 December 2026, second pass: what the first version of summary() got
# ---- worse than the page it replaced, each from a listing that showed it ----

def test_a_text_that_fits_is_shown_whole():
    # The booking sentence was dropped and took the address with it.
    text = "Thursday, 7:30 p.m. Place Marinoni. Complimentary wine and hot chocolate."
    assert D.summary(text) == text


def test_the_summary_still_starts_at_the_first_sentence_that_describes():
    text = "Evènement organisé par l'association Tigre Tango. Cabaret tango avec orchestre et bal."
    assert D.summary(text) == "Cabaret tango avec orchestre et bal."


def test_a_question_is_a_sentence_not_a_keyword_list():
    text = "Vous débutez en informatique ? Cet atelier est fait pour vous."
    assert D.summary(text) == text
    assert not D.is_weak("Vous débutez en informatique ?")
    assert D.is_weak("4 shots.")


def test_a_few_short_sentences_are_not_cut_down_to_the_first():
    text = ("4 bars in Nice Old Town. 4 shots. VIP entry. One unforgettable French Riviera night. "
            "Join the best pub crawl on the Riviera with our local guides and meet travellers from all "
            "over the world tonight.")
    assert D.summary(text) == "4 bars in Nice Old Town. 4 shots. VIP entry. One unforgettable French Riviera night."


def test_a_sentence_exactly_as_long_as_the_line_loses_its_stop_not_its_end():
    text = ("Le Lab'Oratoire est un atelier de recherche vocale ouvert à tous les curieux, débutants ou "
            "confirmés, pour explorer sa voix en groupe et sans jugement.")
    assert len(text) == D.SUMMARY + 1
    assert D.summary(text) == text[:-1]


def test_a_label_gets_no_full_stop_and_a_sentence_gets_one():
    assert D.finish("Concert Funk") == "Concert Funk"
    assert D.finish("Comédie / Café-théâtre / Boulevard") == "Comédie / Café-théâtre / Boulevard"
    assert D.finish("Un sacre du printemps à couper le souffle") == "Un sacre du printemps à couper le souffle."
    assert D.finish("Jeux, ateliers créatifs,") == "Jeux, ateliers créatifs"
    assert D.finish('Il a dit "non !"') == 'Il a dit "non !"'


def test_a_closing_quote_stays_with_its_sentence():
    assert D.sentences('Hi all. "Registration required !" Then we walk.') == [
        "Hi all.", '"Registration required !"', "Then we walk."]


def test_a_heading_on_its_own_line_is_not_the_summary():
    text = ("Le Cirque Phénix\nLa Chine a inventé les arts de l’acrobatie il y a 5000 ans. Aujourd’hui, le "
            "Cirque Phénix et Alain M. Pacherie présentent la nouvelle création des Étoiles du Cirque de "
            "Pékin, un spectacle pour toute la famille.")
    assert D.summary(text) == "La Chine a inventé les arts de l’acrobatie il y a 5000 ans."


def test_markdown_escapes_and_invisible_blanks_go():
    raw = "Learn to sail\\\\\\\\Bring a hat\\- and water\\.\u2800\u2800 See you there"
    assert D.clean(raw) == "Learn to sail\nBring a hat- and water. See you there"


def test_a_listing_card_picked_up_whole_is_not_a_description():
    raw = "Saint-Martin-Vésubie Le Parcours du Petit Alpiniste Add to bookmarks ? 08 November 2026 Ma"
    assert D.clean(raw) == ""


def test_a_producer_named_in_front_of_the_first_sentence_goes():
    raw = "Présenté par ASECA PROD Claude François, l'idole de toute une génération, revit sur scène."
    assert D.clean(raw) == "Claude François, l'idole de toute une génération, revit sur scène."
    # Not a company: the sentence stays as it is.
    kept = "Présenté par les élèves du conservatoire, ce concert clôt la saison."
    assert D.clean(kept) == kept


def test_an_english_price_line_is_about_getting_in():
    assert D.is_weak("Price: EUR 50")
    assert not D.is_weak("The price of fame is the subject of this play.")


def test_a_shouted_line_with_elisions_comes_down_and_acronyms_stay_up():
    assert D._unshout("LA FORMATION A L'ERE DE L'IA") == "La formation a l'ere de l'IA"
    assert D._unshout("ONE-MAN-SHOW DE JEAN-LUC") == "One-man-show de jean-luc"


def test_says_more_is_what_decides_whether_a_page_has_something_to_open():
    line = "Cabaret tango avec orchestre et bal."
    assert not D.says_more(line, line)
    assert not D.says_more(line + " ", line.rstrip("."))
    assert D.says_more(line + " La soirée commence par un cours pour débutants.", line)


def test_booking_that_opens_a_text_goes_after_the_description():
    raw = ("Inscriptions obligatoires à la maison des seniors du Port-République au 04 97 13 53 84. La maison "
           "des seniors Port-République vous propose de venir vous faire maquiller pour votre soirée.")
    assert D.clean(raw).splitlines() == [
        "La maison des seniors Port-République vous propose de venir vous faire maquiller pour votre soirée.",
        "Inscriptions obligatoires à la maison des seniors du Port-République au 04 97 13 53 84."]
    film = ("Réalisé par Akira Kurosawa | 1960 | 2h31 | Japon | VOST.\nLibrement inspirée d’Hamlet, cette "
            "pièce plonge un repas de noces dans une succession d’événements mystérieux.")
    assert D.clean(film).splitlines()[0].startswith("Librement inspirée")
    # A text that is only about booking is left as it is.
    only = "Inscription obligatoire dans vos maisons des seniors."
    assert D.clean(only) == only


# ------------------------------------------ links and contacts from a calendar

def test_a_link_written_out_twice_is_written_once(monkeypatch):
    monkeypatch.setattr(D, "PRINT_CONTACTS", True)
    # A Google Calendar export writes the words and then the address in brackets.
    out = D.clean("Voir la page Facebook (https://www.google.com/url?q=https://www.facebook.com/x&sa=D&usg=AOv)")
    assert out == "Voir la page Facebook"
    out = D.clean("CONTACT : pierre@example.fr (mailto:pierre@example.fr)")
    assert out == "CONTACT : pierre@example.fr"


def test_an_address_or_a_number_stays_only_where_the_text_says_what_it_is_for(monkeypatch):
    monkeypatch.setattr(D, "PRINT_CONTACTS", True)
    assert D.clean("Réservations : pierre@example.fr") == "Réservations : pierre@example.fr"
    assert D.clean("Une soirée de tango dans une grande salle.\npierre.dupont@example.fr") \
        == "Une soirée de tango dans une grande salle."
    # "hôtel" is not "tél": the number here is nobody's booking line.
    assert D.clean("Un atelier d'écriture à l'hôtel de ville 06 12 34 56 78") \
        == "Un atelier d'écriture à l'hôtel de ville"
    assert "06 12 34 56 78" in D.clean("Renseignements au 06 12 34 56 78")


# ----------------------------------------------- small faults found in a sample

def test_a_line_in_lower_case_carries_the_one_before_it_on():
    out = D.summary("Milonga de 20h30 à 23h30\navec auberge espagnole\nDJ :\n6€ (adhérents) / 8€ (non adhérents)")
    assert out.startswith("Milonga de 20h30 à 23h30, avec auberge espagnole.")
    assert "DJ" not in out                      # a label with nothing after it


def test_a_joining_word_goes_with_the_link_it_led_to():
    out = D.clean("Billetterie Weezevent, Billet Reduc et "
                  "https://www.example.org/place-spectacle/ticket-evenement/tango-amor-12345678?utm=x")
    assert out == "Billetterie Weezevent, Billet Reduc"


def test_an_opus_number_does_not_end_the_sentence():
    out = D.summary("Concerto pour piano n°5 en mi bémol majeur, « L'Empereur », op. 73. "
                    "Holly Hyun Choe dirige l'orchestre.")
    assert "op. 73." in out


# --------------------------------------- personal contacts are off by default

def test_mobile_numbers_and_addresses_are_not_printed_unless_switched_on():
    assert D.PRINT_CONTACTS is False
    # The line that was there to give the contact goes whole.
    assert D.clean("Contact Tél. ROSA +33(0)6 21 09 73 82 rosa@example.fr") == ""
    assert D.clean("Tél. Karine : 06 12 34 56 78/ Jeff: 07 12 34 56 78") == ""
    assert D.clean("Réservations : Renseignements et réservations au 06 12 34 56 78 (Sylvia)") == ""
    # A sentence that says more keeps the rest.
    out = D.clean("Participation : 10 € avec RESERVATION OBLIGATOIRE ! Tél. 06 12 34 56 78 ou a.b@example.fr")
    assert out == "Participation : 10 € avec RESERVATION OBLIGATOIRE !"
    out = D.clean("Si votre intérieur conserve un patrimoine remarquable, contactez l'équipe de "
                  "l'Inventaire de la Ville de Nice : inventaire@example.fr")
    assert out.endswith("de la Ville de Nice") and "@" not in out
    assert D.clean("Inscription indispensable pour le cours : Céline 06 12 34 56 78") \
        == "Inscription indispensable pour le cours"
    # The line under the title follows the same rule.
    assert "06" not in D.summary("Milonga du jeudi dans une belle salle.\nRenseignements au 06 12 34 56 78")


def test_a_venue_s_landline_is_printed_either_way():
    assert D.clean("Sur inscription obligatoire au 04 97 07 24 60.") == "Sur inscription obligatoire au 04 97 07 24 60."
