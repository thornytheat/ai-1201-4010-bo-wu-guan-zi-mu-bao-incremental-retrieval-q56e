from collections import defaultdict
from ..domain import InputError, film_anchor, fingerprint
from .contracts import Instruction
from .outcome import checks_for, issue, ops_check


def confirmation_anchor(query, ordering, decision):
    """Anchor for the next turn.

    Only a released caption package confirms a film. When this turn released
    one, remember that film's stable identity. A follow-up that released
    nothing keeps the film it was already about. A fresh query that released
    nothing records no anchor rather than guessing from the ranking.
    """
    released = {item['id'] for item in decision.items}
    for hit in ordering.playback_packages:
        if hit.record.key in released:
            return film_anchor(hit.record)
    if query.followup and query.anchor:
        return query.anchor
    return None


def finalize(query, ordering, source, frame, explanations, denials):
    if source.subtitle_release != frame.subtitle_release:
        raise InputError('handoff state selected a different release')
    decision = issue(query,ordering)
    if type(decision) is not Instruction:
        raise InputError('issue a structured handoff')
    point = frame.subtitle_release
    operational = {'status':decision.status,'items':decision.items,'checks':decision.checks,'details':decision.details}
    audit_source = {'cursor':point.cursor,'generation':point.generation,'edition_digest':point.digest,
                    'notes':query.projection_notes, 'exclusions':denials,'retrieval':explanations,'ordering':ordering.package_summary}
    operational.update(audit_source,reason=ordering.cause,source_quarantine_count=len(source.archive_rejections))
    operational.update(operational_checks=checks_for(decision),shift_readiness=ops_check(query.playback_settings,decision.items))
    return operational,confirmation_anchor(query,ordering,decision)


def receipt_identity(raw, query, subtitle_release):
    scope = fingerprint(sorted(query.actor.roles))
    return fingerprint((query.actor.key,scope,query.actor.operator,query.at,subtitle_release.cursor,fingerprint(raw)))


def audit_receipt(payload):
    manual = payload['status']=='manual-review'
    reference = [item['id'] for item in payload['items']]
    invalid = bool(set(reference)) == manual or len(reference) != len(set(reference))
    if invalid:
        raise InputError('handoff validity mismatch')
    rejected = dict(payload['exclusions'])
    rejected.pop('invalid-restriction',None)
    return {'manual':manual,'unique_references':len(reference),'record_reasons':sum(rejected.values()),
            'generation_proven':bool(payload['edition_digest']),'operation_metrics':len(payload['operational_checks'])}


def replay_summary(replies):
    groups = defaultdict(int)
    publications = defaultdict(int)
    count_items = count_manual = ruled_out = 0
    for answer in replies:
        alignment_basis = audit_receipt(answer)
        count_items += alignment_basis['unique_references']
        count_manual += alignment_basis['manual']
        ruled_out += alignment_basis['record_reasons']
        groups[answer['status']] += 1
        publications[str(answer['cursor'])] += 1
    evaluated = len(replies)
    return {'accepted':evaluated,'selected_rows':count_items,'manual_decisions':count_manual,'excluded_rows':ruled_out,
            'items_per_decision':count_items/evaluated if evaluated else 0,'decision_counts':dict(groups),
            'cursor_counts':dict(publications)}


def seal_receipt(payload, request_id):
    audit = audit_receipt(payload)
    return {**payload,'receipt':request_id,'audit':audit,
            'audit_state':{'is_operational':not audit['manual'],'checked_reasons':audit['record_reasons'],
                           'has_operational_evidence':audit['operation_metrics']>0}}


def operator_copy(receipt):
    keep = {'status','cursor','generation','receipt','edition_digest','audit','checks'}
    return {key:val for key,val in receipt.items() if key in keep}
