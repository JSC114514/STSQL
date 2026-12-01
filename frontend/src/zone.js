export function containsStep(box, frame) {
  return Boolean(frame && [frame.ee_x,frame.ee_y,frame.ee_z].every((v,i) =>
    Number.isFinite(v) && box[2*i] <= v && v <= box[2*i+1]));
}

// 拖动时本地生成与服务端相同的谓词预览；只有释放控件后才执行 SQL。
export function previewSQL(rule) {
  const literal = value => "'" + value.replaceAll("'", "''") + "'";
  const where = ['suite = '+literal(rule.suite)];
  if (rule.task_prompt != null) where.push('task_prompt = '+literal(rule.task_prompt));
  where.push('IN_CLOSED_BOX(ee_x, ee_y, ee_z, ['+rule.zone.join(', ')+'])',
    'step_disp > '+rule.min_step_disp);
  return 'SELECT episode_id, step\nFROM frames_with_task\nWHERE '+where.join('\n  AND ')+'\nORDER BY episode_id, step;';
}
