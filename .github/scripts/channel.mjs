// 只处理稳定版本。旧版本维护包不能让默认安装回退。
export function releaseChannel(version, latest, gitTags = []) {
  const stable = /^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)$/;
  if (!stable.test(version) || !stable.test(latest)) {
    throw new Error('Expected stable release versions');
  }
  const next = version.split('.');
  const newer = candidate => {
    const current = candidate.split('.');
    for (let i = 0; i < 3; i++) {
      if (next[i] !== current[i]) return BigInt(next[i]) < BigInt(current[i]);
    }
    return false;
  };
  const pending = gitTags.some(tag => tag.startsWith('v') && stable.test(tag.slice(1)) && newer(tag.slice(1)));
  return newer(latest) || pending ? 'maintenance-' + next[0] + '-' + next[1] : 'latest';
}
