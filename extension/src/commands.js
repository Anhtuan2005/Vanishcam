export function validCommand(message) {
  if (['scan','cancel','hide','reveal'].includes(message?.action)) return true;
  return message?.action==='select' && Number.isSafeInteger(message.selection?.trackId) && message.selection.trackId>0 &&
    typeof message.selection.epoch==='string' && message.selection.epoch.length>0 && message.selection.epoch.length<=64;
}
