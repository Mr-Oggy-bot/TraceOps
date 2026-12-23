"""Bounded complete-archive validation before any human review is consumed."""
import hashlib,json,os,re,stat
from pathlib import Path,PurePosixPath
from uuid import UUID
from app.ingestion.jsonl import canonical_json
from m5_claims_v2 import VERSION

MAX_FILE_BYTES=8*1024*1024
MAX_ARCHIVE_BYTES=64*1024*1024

def digest(value):return hashlib.sha256(canonical_json(value)).hexdigest()

def unique_object(pairs):
    value={}
    for key,item in pairs:
        if key in value:raise ValueError('archive_duplicate_json_key')
        value[key]=item
    return value

def canonical_uuid(value):
    if not isinstance(value,str) or str(UUID(value))!=value:raise ValueError('archive_noncanonical_uuid')
    return value

class ArchiveReader:
    def __init__(self,directory):
        directory=Path(directory)
        if directory.is_symlink():raise ValueError('archive_unsafe_path')
        self.root=directory.resolve(strict=True);self.total=0;self.seen=set()

    def read(self,name):
        if (not isinstance(name,str) or not name or '\\' in name or ':' in name
                or PurePosixPath(name).is_absolute() or any(p in {'','..','.'} for p in name.split('/'))):
            raise ValueError('archive_unsafe_path')
        path=self.root
        for component in name.split('/'):
            path=path/component
            if path.is_symlink():raise ValueError('archive_unsafe_path')
        try:
            resolved=path.resolve(strict=True)
            if not resolved.is_relative_to(self.root):raise ValueError('archive_unsafe_path')
            descriptor=os.open(path,os.O_RDONLY|getattr(os,'O_NOFOLLOW',0)|getattr(os,'O_NONBLOCK',0))
        except OSError as error:raise ValueError('archive_missing_or_unsafe_file') from error
        with os.fdopen(descriptor,'rb') as stream:
            info=os.fstat(stream.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_size>MAX_FILE_BYTES:raise ValueError('archive_file_limit')
            if name not in self.seen and self.total+info.st_size>MAX_ARCHIVE_BYTES:raise ValueError('archive_total_limit')
            encoded=stream.read(MAX_FILE_BYTES+1)
            if len(encoded)>MAX_FILE_BYTES:raise ValueError('archive_file_limit')
            if name not in self.seen:
                self.total+=len(encoded);self.seen.add(name)
                if self.total>MAX_ARCHIVE_BYTES:raise ValueError('archive_total_limit')
        try:value=json.loads(encoded,object_pairs_hook=unique_object)
        except (ValueError,UnicodeError) as error:raise ValueError('archive_invalid_json') from error
        return value,hashlib.sha256(encoded).hexdigest()

    def json(self,name):return self.read(name)[0]

def integer(value):return type(value) is int and value>=0

def validate_complete_archive(reader,publication,reconciliations,packet,mapping):
    """Bind every exported source occurrence to canonical DB reconstruction.

    The publication, packet and mapping are separately schema/canonical checked
    by the importer; their on-disk copies must match exactly here as well.
    """
    if reader.json('evaluation.json')!=publication:raise ValueError('archive_publication_changed')
    complete=reader.json('complete.json')
    required={'schema_version','publication_id','publication_sha256','packet_sha256','reconciliation_index_sha256',
              'run_count','new_investigations','new_provider_intents','new_provider_attempts','human_audit'}
    if (not isinstance(complete,dict) or set(complete)!=required
            or complete['schema_version']!=publication['schema_version']
            or complete['publication_id']!=publication['id'] or complete['publication_sha256']!=digest(publication)
            or complete['packet_sha256']!=digest(packet) or complete['human_audit']!='PENDING'
            or any(type(complete[key]) is not int or complete[key]!=0 for key in ('new_investigations','new_provider_intents','new_provider_attempts'))):
        raise ValueError('review_archive_incomplete_or_changed')
    if digest(reader.json('protocol.json'))!=publication['manifest']['protocol_sha256']:
        raise ValueError('archive_protocol_hash')
    rows={canonical_uuid(row['investigation_id']):row for row in publication['results']}
    if len(rows)!=len(publication['results']) or not 1<=len(rows)<=360:raise ValueError('archive_run_membership')
    if not integer(complete['run_count']) or complete['run_count']!=len(rows):raise ValueError('archive_run_count')
    expected={r['source_units'][0]['investigation_id']:r for r in reconciliations if r['source_units']}
    if set(expected)!=set(rows) or len(expected)!=len(reconciliations):raise ValueError('archive_canonical_run_membership')
    index=reader.json('private/source-reconciliation/index.json')
    if not isinstance(index,dict) or digest(index)!=complete['reconciliation_index_sha256']:
        raise ValueError('archive_index_hash')
    if set(index)!={'schema_version','runs','run_count','source_count','included_count','excluded_count'} or index['schema_version']!=2:
        raise ValueError('archive_index_schema')
    if not isinstance(index['runs'],list) or len(index['runs'])!=len(rows) or index['run_count']!=len(rows):raise ValueError('archive_run_count')
    seen=set();units_seen=set();totals={'source_count':0,'included_count':0,'excluded_count':0}
    for entry in index['runs']:
        if not isinstance(entry,dict) or set(entry)!={'investigation_id','file','sha256','source_count','included_count','excluded_count'}:
            raise ValueError('archive_entry_schema')
        identity=canonical_uuid(entry['investigation_id'])
        if identity not in rows or identity in seen:raise ValueError('archive_run_membership')
        seen.add(identity)
        if entry['file']!='runs/'+identity+'.json':raise ValueError('archive_unsafe_path')
        shard,sha256=reader.read('private/source-reconciliation/'+entry['file'])
        if sha256!=entry['sha256']:raise ValueError('archive_shard_hash')
        if not isinstance(shard,dict) or shard.get('version')!=VERSION or shard.get('missing_claims')!=[]:
            raise ValueError('archive_source_partition')
        units=shard.get('source_units');row=rows[identity]
        if not isinstance(units,list) or not 1<=len(units)<=4096:raise ValueError('archive_source_limit')
        for unit in units:
            if (not isinstance(unit,dict) or unit.get('investigation_id')!=identity or type(unit.get('included')) is not bool
                    or unit.get('case_id')!=row['case_id'] or unit.get('strategy')!=row['strategy']
                    or type(unit.get('repetition')) is not int or unit.get('repetition')!=row['repetition']):raise ValueError('archive_source_identity')
            claim=unit.get('claim_id')
            if not isinstance(claim,str) or not re.fullmatch('[0-9a-f]{64}',claim) or claim in units_seen:
                raise ValueError('archive_duplicate_source')
            units_seen.add(claim)
            if claim!=digest([VERSION,identity,unit['field_path'],unit['raw_value'],unit['evidence_ids']]):
                raise ValueError('archive_source_identity')
            raw=unit['raw_value'];text=raw if isinstance(raw,str) else canonical_json(raw).decode()
            if unit['text']!=text:raise ValueError('archive_source_raw_value')
        included=[u for u in units if u['included']];excluded=[u for u in units if not u['included']]
        if shard.get('included')!=included or shard.get('excluded')!=excluded or shard!=expected[identity]:
            raise ValueError('archive_source_partition')
        counts={'source_count':len(units),'included_count':len(included),'excluded_count':len(excluded)}
        if any(not integer(entry[key]) or entry[key]!=value for key,value in counts.items()):raise ValueError('archive_source_counts')
        for key,value in counts.items():totals[key]+=value
    if seen!=set(rows) or any(not integer(index[key]) or index[key]!=value for key,value in totals.items()):
        raise ValueError('archive_source_counts')
    if reader.json('reviewer-packet.json')!=packet or reader.json('private/private-assignments.json')!=mapping:
        raise ValueError('review_packet_or_assignment_changed')
    included=[u for r in reconciliations if r['repetition']==1 for u in r['included']]
    assigned=[r['claim_id'] for r in mapping['assignments']];packet_ids=[r['packet_id'] for r in packet['claims']]
    if (len(set(assigned))!=len(assigned) or set(assigned)!={u['claim_id'] for u in included}
            or len(set(packet_ids))!=len(packet_ids) or set(packet_ids)!={r['packet_id'] for r in mapping['assignments']}
            or mapping['included_count']!=len(included) or mapping['assigned_count']!=len(assigned) or mapping['missing_claims']):
        raise ValueError('archive_assignment_partition')
    return {'run_count':len(rows),**totals,'bytes_checked':reader.total}
