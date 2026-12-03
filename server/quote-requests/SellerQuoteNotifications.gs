/** Seller-only SOLAPI alerts. Disabled until owner setup; never exposed through doPost. */
const SELLER_SMS_SHEET='판매자견적알림';
const SELLER_SMS_HEADERS=['요청UUID','견적접수번호','접수시각(UTC)','상태','발송시도ID',
  '시도시각(UTC)','갱신시각(UTC)','메시지ID','결과코드','오류코드','수신번호해시','발신번호해시'];
const SELLER_SMS_STATES=['SENDING','ACCEPTED','FAILED','UNKNOWN','CANCELLED'];
const SELLER_SMS_QUOTE_STATES=['신규','견적확정','견적발송완료','입금확인','배송완료','구매취소'];

function sellerQuoteSmsSettings_() {
  const props=PropertiesService.getScriptProperties();
  const settings=quoteSmsSettings_();
  const to=String(props.getProperty('SELLER_SMS_TO')||'').replace(/\D/g,'');
  const since=Date.parse(props.getProperty('SELLER_SMS_STARTED_AT')||'');
  return Object.assign(settings,{to:to,since:since,
    enabled:props.getProperty('SELLER_SMS_ENABLED')==='1',
    ready:settings.configured && /^0\d{8,10}$/.test(to) && Number.isFinite(since)});
}

function sellerQuoteSmsScanContext_(settings) {
  return String(settings.since)+':'+hash_(settings.to)+':'+hash_(settings.senderPhone);
}
function sellerQuoteSmsScanFresh_(props,settings,now) {
  const next=Number(props.getProperty('SELLER_SMS_NEXT_SCAN')||0);
  return props.getProperty('SELLER_SMS_SCANNED_SEQUENCE')===String(props.getProperty('LAST_SEQUENCE')||'0') &&
    props.getProperty('SELLER_SMS_SCAN_CONTEXT')===sellerQuoteSmsScanContext_(settings) &&
    Number.isFinite(next) && now<next && next<=now+3600000;
}

/** Owner only, AFTER a separately requested deployment and recipient verification.
 * Creates only the alert journal and a dedicated minute trigger. Sends nothing itself.
 * A first enable/re-enable starts NOW, so old quotes never become a notification backlog.
 */
function setupSellerQuoteSmsNotifications() {
  return lock_(() => {
    const props=PropertiesService.getScriptProperties(),settings=sellerQuoteSmsSettings_();
    assert_(settings.configured && /^0\d{8,10}$/.test(settings.to),'NOT_READY');
    sellerQuoteSmsRows_(namedSheet_(SELLER_SMS_SHEET,SELLER_SMS_HEADERS,true));
    if(!ScriptApp.getProjectTriggers().some(t=>t.getHandlerFunction()==='dispatchSellerQuoteSmsNotifications'))
      ScriptApp.newTrigger('dispatchSellerQuoteSmsNotifications').timeBased().everyMinutes(1).create();
    if(!settings.enabled || !Number.isFinite(settings.since)){
      props.setProperty('SELLER_SMS_STARTED_AT',new Date().toISOString());
      props.deleteProperty('SELLER_SMS_SCAN_CONTEXT');
    }
    props.setProperty('SELLER_SMS_ENABLED','1');
    return {enabled:true,startedAt:props.getProperty('SELLER_SMS_STARTED_AT')};
  });
}

/** Owner-only journal summary. Does not call SOLAPI or disclose phone numbers/keys. */
function sellerQuoteSmsNotificationStatus() {
  return lock_(() => {
    const settings=sellerQuoteSmsSettings_(),counts={};
    if(Number.isFinite(settings.since))
      sellerQuoteSmsRows_(namedSheet_(SELLER_SMS_SHEET,SELLER_SMS_HEADERS,false))
        .forEach(entry=>{counts[entry.row[3]]=(counts[entry.row[3]]||0)+1;});
    return {enabled:settings.enabled,configured:settings.ready,
      startedAt:Number.isFinite(settings.since)?new Date(settings.since).toISOString():'',counts:counts};
  });
}

function sellerQuoteSmsRows_(sheet) {
  const seen=new Set(),receipts=new Set();
  return namedRows_(sheet,SELLER_SMS_HEADERS.length).map((row,index)=>({row:row,index:index}))
    .filter(entry=>entry.row.some(value=>value!==''))
    .map(entry=>{
      const row=entry.row,id=String(row[0]);
      assert_(UUID_PATTERN.test(id) && !seen.has(id) && !receipts.has(String(row[1])) &&
        RFQ_RECEIPT_PATTERN.test(String(row[1])) &&
        Number.isFinite(Date.parse(String(row[2]))) && SELLER_SMS_STATES.includes(row[3]) &&
        UUID_PATTERN.test(String(row[4])) && Number.isFinite(Date.parse(String(row[5]))) &&
        /^[a-f0-9]{64}$/.test(String(row[10])) && /^[a-f0-9]{64}$/.test(String(row[11])),'NOT_READY');
      seen.add(id);receipts.add(String(row[1]));return entry;
    });
}

/** Read only committed quote metadata; never repair, migrate, or modify business records. */
function sellerQuoteSmsSources_() {
  if(twoBookActive_())return twoTabRecords_().map(record=>({
    id:String(record.row[0]),receipt:String(record.row[16]),created:String(record.row[2]),status:record.row[9]}));
  if(quoteStorageConfigured_())return quoteIndexEntries_()
    .filter(entry=>entry.values[QI.phase]==='COMMITTED').map(entry=>({
      id:String(entry.values[QI.id]),receipt:String(entry.values[QI.receipt]),
      created:String(entry.values[QI.created]),status:entry.values[QI.status]}));
  return receiptRows_(sheet_()).filter(row=>row[0]).map(row=>({
    id:String(row[0]),receipt:String(row[16]),created:String(row[2]),status:row[9]}));
}

/** Persist a unique attempt BEFORE network I/O. Reuse this run's read-only quote snapshot. */
function claimSellerQuoteSms_(scan) {
  return lock_(() => {
    const settings=sellerQuoteSmsSettings_();
    if(!settings.enabled || !settings.ready || sellerQuoteSmsScanContext_(settings)!==scan.context)return null;
    const props=PropertiesService.getScriptProperties();
    // A quote may have been closed while the unlocked snapshot was being read.
    if(String(props.getProperty('LAST_SEQUENCE')||'0')!==scan.sequence)return null;
    const sheet=namedSheet_(SELLER_SMS_SHEET,SELLER_SMS_HEADERS,false);
    const entries=sellerQuoteSmsRows_(sheet),now=Date.now(),timestamp=new Date(now).toISOString();
    const seen=new Set(entries.map(entry=>String(entry.row[0])));
    const receipts=new Set(entries.map(entry=>String(entry.row[1])));
    entries.filter(entry=>entry.row[3]==='SENDING' && now-Date.parse(entry.row[5])>=600000)
      .forEach(entry=>{
        const row=entry.row.slice();row[3]='UNKNOWN';row[6]=timestamp;row[9]='INTERRUPTED';
        quoteWriteVerified_(sheet,entry.index+2,row);
        entry.row=row;
      });
    // The committed quote itself is the durable pending item: an interrupted scan
    // needs no cursor advance and finds the same receipt on the next minute tick.
    const candidate=scan.sources.filter(item=>{
      const created=Date.parse(item.created);
      return SELLER_SMS_QUOTE_STATES.includes(item.status) && created>=settings.since && created<=now &&
        created+QUOTE_RETENTION_MS>now && !seen.has(item.id) && !receipts.has(item.receipt);
    }).sort((a,b)=>Date.parse(a.created)-Date.parse(b.created) || a.id.localeCompare(b.id))[0];
    // Only cache the sequence captured BEFORE the snapshot, never a newer receipt's
    // sequence. Keep polling while work may remain, including a budget/interruption exit.
    const next=candidate?now+60000:entries.filter(entry=>entry.row[3]==='SENDING')
      .reduce((time,entry)=>Math.min(time,Date.parse(entry.row[5])+600000),now+3600000);
    props.setProperties({SELLER_SMS_SCANNED_SEQUENCE:scan.sequence,
      SELLER_SMS_SCAN_CONTEXT:scan.context,SELLER_SMS_NEXT_SCAN:String(next)},false);
    if(!candidate)return null;
    const receipt=RFQ_RECEIPT_PATTERN.exec(candidate.receipt);
    assert_(UUID_PATTERN.test(candidate.id) && receipt &&
      receipt[1]===receiptDay_(candidate.created),'NOT_READY');
    const row=[candidate.id,candidate.receipt,candidate.created,'SENDING',Utilities.getUuid(),
      timestamp,timestamp,'','','',hash_(settings.to),hash_(settings.senderPhone)];
    quoteWriteVerified_(sheet,sheet.getLastRow()+1,row);
    return {row:row,settings:settings};
  });
}

function sendSellerQuoteSms_(job) {
  const current=sellerQuoteSmsSettings_();
  if(!current.enabled || !current.ready || current.since!==job.settings.since ||
    hash_(current.to)!==job.row[10] || hash_(current.senderPhone)!==job.row[11])
    return {state:'CANCELLED',code:'',error:'SETTINGS_CHANGED',messageId:''};
  const message='[나무팜] 새 견적\n'+job.row[1]+'\n나피/앱에서 확인하세요.';
  let response;
  try {
    response=UrlFetchApp.fetch(SOLAPI_ENDPOINT,{
      method:'post',contentType:'application/json',muteHttpExceptions:true,
      headers:{Authorization:quoteSmsAuthorization_(job.settings)},
      payload:JSON.stringify({messages:[{to:job.settings.to,from:job.settings.senderPhone,
        text:message,autoTypeDetect:true,customFields:{sellerAlertAttempt:job.row[4]}}],
        showMessageList:true,allowDuplicates:false})
    });
  } catch (_) {return {state:'UNKNOWN',code:'',error:'NETWORK',messageId:''};}
  const http=response.getResponseCode();let result;
  try {result=JSON.parse(response.getContentText());}
  catch (_) {return {state:'UNKNOWN',code:'',error:'INVALID_RESPONSE',messageId:''};}
  if(!result || typeof result!=='object')
    return {state:'UNKNOWN',code:'',error:'INVALID_RESPONSE',messageId:''};
  const accepted=Array.isArray(result.messageList)?result.messageList:[];
  const failed=Array.isArray(result.failedMessageList)?result.failedMessageList:[];
  if(http>=200 && http<300 && accepted.length===1 && failed.length===0){
    const item=accepted[0];
    if(item && ['2000','4000'].includes(String(item.statusCode)) &&
      /^M[A-Za-z0-9_-]+$/.test(String(item.messageId||'')) && item.customFields &&
      item.customFields.sellerAlertAttempt===job.row[4])
      return {state:'ACCEPTED',code:String(item.statusCode),error:'',messageId:String(item.messageId)};
  }
  // Keep contradictory acceptance/rejection responses UNKNOWN. No raw provider
  // text is logged or persisted: it can contain customer/recipient information.
  if(accepted.length===0 && failed.length===1 && failed[0] &&
    /^[1234]\d{3}$/.test(String(failed[0].statusCode||'')) &&
    !['2000','3000','4000'].includes(String(failed[0].statusCode)))
    return {state:'FAILED',code:String(failed[0].statusCode),error:'REJECTED',messageId:''};
  if(http>=400 && http<500 && accepted.length===0 && failed.length===0)
    return {state:'FAILED',code:'',error:'HTTP_'+http,messageId:''};
  return {state:'UNKNOWN',code:'',error:'AMBIGUOUS_RESPONSE',messageId:''};
}

function finishSellerQuoteSms_(job,result) {
  lock_(() => {
    const sheet=namedSheet_(SELLER_SMS_SHEET,SELLER_SMS_HEADERS,false);
    const entry=sellerQuoteSmsRows_(sheet).find(item=>item.row[0]===job.row[0]);
    assert_(entry && entry.row[4]===job.row[4],'CONFLICT');
    // Allow a late response to resolve the SAME interrupted attempt, never a new send.
    assert_(['SENDING','UNKNOWN'].includes(entry.row[3]),'CONFLICT');
    const row=entry.row.slice();row[3]=result.state;row[6]=new Date().toISOString();
    row[7]=result.messageId;row[8]=result.code;row[9]=result.error;
    quoteWriteVerified_(sheet,entry.index+2,row);
  });
}

/** Owner-installed trigger; no doPost action calls this function. */
function dispatchSellerQuoteSmsNotifications() {
  try {dispatchSellerQuoteSms_();}
  catch (_) {console.warn(JSON.stringify({event:'seller_quote_sms',code:'DISPATCH_ERROR'}));}
}

/** Default OFF performs no Sheet/network I/O; receipt and FCM handlers are unchanged. */
function dispatchSellerQuoteSms_() {
  const settings=sellerQuoteSmsSettings_();
  if(!settings.enabled)return;
  if(!settings.ready){
    console.warn(JSON.stringify({event:'seller_quote_sms',code:'NOT_CONFIGURED'}));return;
  }
  // Idle ticks read only Script Properties: no ScriptLock and no Sheet I/O.
  const props=PropertiesService.getScriptProperties();
  if(sellerQuoteSmsScanFresh_(props,settings,Date.now()))return;
  // Take a short commit barrier before the snapshot, then release the common lock
  // for all annual-workbook reads. Concurrent writes leave the captured sequence old.
  const scan=lock_(() => {
    const current=sellerQuoteSmsSettings_();
    if(!current.enabled || !current.ready || sellerQuoteSmsScanFresh_(props,current,Date.now()))return null;
    return {sequence:String(props.getProperty('LAST_SEQUENCE')||'0'),
      context:sellerQuoteSmsScanContext_(current)};
  });
  if(!scan)return;
  scan.sources=sellerQuoteSmsSources_(); // At most once per invocation, outside ScriptLock.
  const started=Date.now();
  for(let count=0;count<5 && Date.now()-started<45000;count++){
    const job=claimSellerQuoteSms_(scan);if(!job)return;
    finishSellerQuoteSms_(job,sendSellerQuoteSms_(job));
  }
}
