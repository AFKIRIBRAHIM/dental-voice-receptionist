"""Fixed replies for the moments that must be exact: read-backs, confirmations, emergencies.

Kept short and natural. Every key exists in English and Dutch (a test checks this).
"""

from receptionist.knowledge import Lang

TEMPLATES: dict[str, dict[Lang, str]] = {
    "greeting": {
        "en": "Hello, you're speaking with the AI assistant of {clinic}. How can I help you?",
        "nl": "Goeiedag, u spreekt met de AI-assistent van {clinic}. Waarmee kan ik u helpen? "
        "You can also speak English.",
    },
    # --- identification ---
    "ask_identity": {
        "en": "Sure. Could I have your phone number, date of birth and last name?",
        "nl": "Natuurlijk. Mag ik uw telefoonnummer, geboortedatum en achternaam?",
    },
    "ask_identity_book": {
        "en": "Of course. Could I have your name, phone number and date of birth?",
        "nl": "Natuurlijk. Mag ik uw naam, telefoonnummer en geboortedatum?",
    },
    "not_found": {
        "en": "Sorry, I can't find you with those details. Could you check them once more?",
        "nl": "Sorry, ik vind u niet terug met die gegevens. Wilt u ze nog eens nakijken?",
    },
    "not_found_book": {
        "en": "Sorry, I can't find you with those details. Could you check them? "
        "If you're new here, I can register you as well.",
        "nl": "Sorry, ik vind u niet terug met die gegevens. Wilt u ze nakijken? "
        "Bent u nieuw, dan kan ik u ook inschrijven.",
    },
    "not_found_twice": {
        "en": "I'm sorry, I still can't find you. A colleague will call you back on {phone}.",
        "nl": "Het spijt me, ik vind u nog steeds niet. Een collega belt u terug op {phone}.",
    },
    "phone_too_short": {
        "en": "That number seems too short. Could you give it again, digit by digit?",
        "nl": "Dat nummer lijkt te kort. Wilt u het nog eens geven, cijfer per cijfer?",
    },
    "phone_too_long": {
        "en": "That number seems too long. Could you give it again, digit by digit?",
        "nl": "Dat nummer lijkt te lang. Wilt u het nog eens geven, cijfer per cijfer?",
    },
    "phone_foreign": {
        "en": "Sorry, I can only take Belgian or Dutch phone numbers.",
        "nl": "Sorry, ik kan alleen Belgische of Nederlandse nummers noteren.",
    },
    "phone_invalid": {
        "en": "Hmm, that doesn't look like a phone number. Could you repeat it?",
        "nl": "Hm, dat lijkt geen telefoonnummer. Wilt u het herhalen?",
    },
    "phone_give_up": {
        "en": "Sorry, I can't get your number right. A colleague can help you if you call "
        "back during opening hours.",
        "nl": "Sorry, het lukt me niet om uw nummer te noteren. Een collega helpt u graag als "
        "u terugbelt tijdens de openingsuren.",
    },
    "date_unclear": {
        "en": "Sorry, I didn't catch your date of birth. Could you give day, month and year?",
        "nl": "Sorry, ik heb uw geboortedatum niet goed begrepen. Wilt u dag, maand en jaar geven?",
    },
    "name_unclear": {
        "en": "Could you spell your last name for me, letter by letter?",
        "nl": "Wilt u uw achternaam voor mij spellen, letter per letter?",
    },
    "register_declined": {
        "en": "Sorry about that. Could you spell your last name for me, letter by letter, and "
        "tell me what else was wrong?",
        "nl": "Excuses. Wilt u uw achternaam letter per letter spellen, en zeggen wat er nog "
        "niet klopte?",
    },
    "confirm_register": {
        "en": "Let me check: {first_name} {last_name}, that's {spelled}. Born {born}, "
        "phone {phone}. Is that all correct?",
        "nl": "Even controleren: {first_name} {last_name}, gespeld {spelled}. Geboren op "
        "{born}, telefoon {phone}. Klopt dat allemaal?",
    },
    # --- after identification ---
    "your_appointments": {
        "en": "Thanks, {name}. You have {list}.",
        "nl": "Dank u, {name}. U hebt {list}.",
    },
    "no_appointments": {
        "en": "Thanks, {name}. I don't see any upcoming appointments for you.",
        "nl": "Dank u, {name}. Ik zie geen komende afspraken voor u.",
    },
    "appointment_item": {"en": "a {type} on {when}", "nl": "een {type} op {when}"},
    "and": {"en": "and", "nl": "en"},
    # --- read-back before a change ---
    "confirm_book": {
        "en": "So that's a {type} with {dentist} on {when}. Shall I book it?",
        "nl": "Dat wordt dan een {type} bij {dentist} op {when}. Zal ik die vastleggen?",
    },
    "confirm_reschedule": {
        "en": "I'll move your {type} from {old} to {new}, with {dentist}. Is that right?",
        "nl": "Ik verplaats uw {type} van {old} naar {new}, bij {dentist}. Is dat goed?",
    },
    "confirm_cancel": {
        "en": "Shall I cancel your {type} on {when}?",
        "nl": "Zal ik uw {type} op {when} annuleren?",
    },
    "late_cancel_note": {
        "en": " Just so you know: that's less than {hours} hours away, so a fee of {fee} euros "
        "applies.",
        "nl": " Even ter info: dat is binnen de {hours} uur, dus we rekenen {fee} euro aan.",
    },
    # --- after the caller's answer ---
    "booked": {
        "en": "Done, you're booked for {when}. Anything else I can help with?",
        "nl": "Gelukt, uw afspraak staat op {when}. Kan ik u nog ergens mee helpen?",
    },
    "rescheduled": {
        "en": "Done, your appointment is now on {when}. Anything else I can help with?",
        "nl": "Gelukt, uw afspraak staat nu op {when}. Kan ik u nog ergens mee helpen?",
    },
    "cancelled": {
        "en": "Done, it's cancelled. Anything else I can help with?",
        "nl": "Gelukt, die is geannuleerd. Kan ik u nog ergens mee helpen?",
    },
    "declined": {
        "en": "No problem. What would you like to change?",
        "nl": "Geen probleem. Wat wilt u aanpassen?",
    },
    "slot_gone": {
        "en": "Sorry, that time was just taken. Shall I look for another one?",
        "nl": "Sorry, dat moment is net vergeven. Zal ik een ander zoeken?",
    },
    "anything_else": {
        "en": "Anything else I can help with?",
        "nl": "Kan ik u nog ergens mee helpen?",
    },
    # --- urgency and escalation ---
    "urgent_identify": {
        "en": "That sounds painful. I'll look for an urgent appointment for you. Could I have "
        "your phone number, date of birth and last name?",
        "nl": "Dat klinkt pijnlijk. Ik zoek een spoedafspraak voor u. Mag ik uw telefoonnummer, "
        "geboortedatum en achternaam?",
    },
    "urgent_no_slot": {
        "en": "I'm sorry, there's no urgent appointment free. A colleague will call you back "
        "as soon as possible on {phone}.",
        "nl": "Het spijt me, er is geen spoedafspraak meer vrij. Een collega belt u zo snel "
        "mogelijk terug op {phone}.",
    },
    "callback_too": {
        "en": " A colleague will also call you back on {phone}.",
        "nl": " Een collega belt u ook terug op {phone}.",
    },
    "escalated": {
        "en": "I'll ask a colleague to call you back as soon as possible on {phone}.",
        "nl": "Ik vraag een collega om u zo snel mogelijk terug te bellen op {phone}.",
    },
    "off_topic": {
        "en": "Sorry, I can only help with questions about our practice and your appointments.",
        "nl": "Sorry, ik kan u alleen helpen met vragen over onze praktijk en uw afspraken.",
    },
    "unsure": {
        "en": "I'm not sure about that, but a colleague can tell you.",
        "nl": "Dat weet ik niet zeker, maar een collega kan het u zeggen.",
    },
    # --- closing and problems ---
    "goodbye": {
        "en": "Thanks for calling. Goodbye!",
        "nl": "Bedankt voor uw telefoontje. Tot ziens!",
    },
    "recap_goodbye": {
        "en": "To sum up: {recap}. Thanks for calling, goodbye!",
        "nl": "Even samengevat: {recap}. Bedankt voor uw telefoontje, tot ziens!",
    },
    "done_book": {"en": "your {type} is booked for {when}", "nl": "uw {type} staat op {when}"},
    "done_reschedule": {
        "en": "your {type} is moved to {when}",
        "nl": "uw {type} is verplaatst naar {when}",
    },
    "done_cancel": {
        "en": "your {type} on {when} is cancelled",
        "nl": "uw {type} op {when} is geannuleerd",
    },
    "done_callback": {
        "en": "a colleague will call you back on {phone}",
        "nl": "een collega belt u terug op {phone}",
    },
    "say_again": {
        "en": "Sorry, I didn't quite get that. Could you say it again?",
        "nl": "Sorry, dat heb ik niet goed begrepen. Wilt u het nog eens zeggen?",
    },
    "technical": {
        "en": "Sorry, I'm having a technical problem. Could you try again in a moment?",
        "nl": "Sorry, ik heb een technisch probleem. Wilt u het zo meteen opnieuw proberen?",
    },
}


def say(key: str, lang: Lang, **values: object) -> str:
    return TEMPLATES[key][lang].format(**values)


def join_list(items: list[str], lang: Lang) -> str:
    """'a, b and c' / 'a, b en c'."""
    if len(items) <= 1:
        return "".join(items)
    return f"{', '.join(items[:-1])} {say('and', lang)} {items[-1]}"
