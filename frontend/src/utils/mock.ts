// 模拟 AI 回复：根据用户问题关键词返回不同的回答
// 目前是本地模拟，后续接入真实后端 SSE 接口后替换

export function generateReply(userText: string): string {
  if (userText.includes('不开机') || userText.includes('开不了')) {
    return '机器人不开机通常有以下几个原因，请按顺序排查：\n\n1. 检查电源适配器是否插好，插座是否有电\n2. 长按电源键10-15秒强制重置后再开机\n3. 长时间未使用可能电池过度放电，充电30分钟后再试\n4. 以上都无效可能是硬件故障，建议联系售后检测'
  }
  if (userText.includes('选') || userText.includes('买') || userText.includes('推荐')) {
    return '选购扫地机器人主要看以下几个维度：\n\n1. 导航方式：优先选激光导航（LDS），比视觉导航更稳定\n2. 吸力大小：日常家用2000Pa以上足够，有宠物建议3000Pa+\n3. 电池容量：建议5000mAh以上，大户型需要更长续航\n4. 拖地功能：有拖地需求选扫拖一体，注意是否支持自动洗拖布\n5. 品牌售后：优先选大品牌，售后和配件更有保障'
  }
  if (userText.includes('维护') || userText.includes('保养') || userText.includes('清理')) {
    return '日常维护保养建议：\n\n1. 每次使用后清理尘盒，建议每周彻底清洗一次\n2. 滚刷每周清理一次缠绕的毛发，每3-6个月更换\n3. 边刷每月清理一次，注意不要强行拉扯\n4. 滤网每周拍打除尘，建议每1-2个月更换\n5. 传感器（悬崖传感器、碰撞传感器）每月用干布擦拭\n6. 电池长期不用时充至50%电量，放在阴凉干燥处保存'
  }
  if (userText.includes('吸力') || userText.includes('变小') || userText.includes('弱')) {
    return '吸力变小通常有以下几个原因：\n\n1. 尘盒已满：清空尘盒后再试\n2. 滤网堵塞：取出滤网拍打除尘或更换新滤网\n3. 滚刷缠绕毛发：清理滚刷上的毛发和杂物\n4. 吸口堵塞：检查主吸口是否有异物堵塞\n5. 吸力档位设置：确认是否误触调到了静音/节能模式\n6. 电机老化：使用多年后电机性能下降，需联系售后检测'
  }
  return '好的，关于「' + userText + '」这个问题，我来为你解答。\n\n根据知识库中的相关资料，建议你从以下几个方面入手排查和处理。如果问题比较复杂，也可以随时联系品牌售后获取专业帮助。\n\n还有其他问题可以继续问我。'
}

// Agent 思考过程的模拟步骤
export function generateThoughtSteps(userText: string): string[] {
  return [
    '任务规划：共2步 - 1.检索知识库 2.生成回答',
    '调用工具 rag_summarize("' + userText.slice(0, 15) + '") → 找到3条相关文档',
    '调用工具 bge_rerank → 重排序完成，取Top3',
    '生成最终回答',
  ]
}

// 延迟工具
export function sleep(ms: number): Promise<void> {
  return new Promise(resolve => setTimeout(resolve, ms))
}
